"""
Reddit news & community discussion ingestion.

Multi-tier public Reddit retrieval (no OAuth key required):
1. Reddit public JSON search (`www.reddit.com/search.json`) + top thread comments.
2. PullPush Reddit archive/search API (`api.pullpush.io`) when direct Reddit
   JSON blocks or rate-limits unauthenticated server requests.
3. Reddit public RSS fallback (`www.reddit.com/search.rss`).

All text is sanitized against indirect prompt injection before storage or RAG.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import re
import urllib.parse
import feedparser
import httpx

from config.settings import settings
from security.guardrails import sanitize_untrusted_text
from security.url_validator import validate_external_url

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(_TAG_RE.sub(" ", raw))
    return re.sub(r"\s+", " ", text).strip()


def _fetch_post_comments(client: httpx.Client, permalink: str, limit: int = 5) -> list[str]:
    """Fetch top non-bot comments from a Reddit post's JSON thread."""
    if not permalink or not permalink.startswith("/r/"):
        return []
    url = f"https://www.reddit.com{permalink}.json?limit={limit + 4}&sort=top&depth=1"
    safe, _ = validate_external_url(url, resolve_dns=False)
    if not safe:
        return []

    try:
        resp = client.get(url, timeout=8.0)
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if not isinstance(payload, list) or len(payload) < 2:
            return []
        children = payload[1].get("data", {}).get("children", [])
        comments: list[str] = []
        for child in children:
            if child.get("kind") != "t1":
                continue
            cdata = child.get("data", {})
            author = cdata.get("author", "")
            body = (cdata.get("body") or "").strip()
            score = cdata.get("score", 0)
            if not body or body in ("[deleted]", "[removed]") or author == "AutoModerator":
                continue
            if len(body) < 20:
                continue
            cleaned_body = sanitize_untrusted_text(body, max_chars=500)
            comments.append(f"[Comment, score {score}]: {cleaned_body}")
            if len(comments) >= limit:
                break
        return comments
    except Exception:
        return []


def _fetch_pullpush_comments(client: httpx.Client, submission_id: str, limit: int = 4) -> list[str]:
    """Fetch comments for a submission ID from PullPush."""
    if not submission_id:
        return []
    try:
        resp = client.get(
            "https://api.pullpush.io/reddit/search/comment/",
            params={"link_id": submission_id, "size": limit + 4},
            timeout=6.0,
        )
        if resp.status_code != 200:
            return []
        items = resp.json().get("data", [])
        comments: list[str] = []
        for item in items:
            body = (item.get("body") or "").strip()
            author = item.get("author", "")
            score = item.get("score", 0)
            if not body or body in ("[deleted]", "[removed]") or author == "AutoModerator":
                continue
            if len(body) < 20:
                continue
            cleaned = sanitize_untrusted_text(body, max_chars=500)
            comments.append(f"[Comment, score {score}]: {cleaned}")
            if len(comments) >= limit:
                break
        return comments
    except Exception:
        return []


def _search_pullpush(
    client: httpx.Client,
    query: str,
    max_results: int,
    include_comments: bool,
) -> list[dict]:
    """Fallback using PullPush public Reddit search API."""
    # Keep PullPush query concise (3-4 core keywords) so search stays fast (<5s)
    core_tokens = [tok for tok in query.split() if not re.fullmatch(r"\d{4}", tok)]
    pp_query = " ".join(core_tokens[:4]) if core_tokens else query
    try:
        with httpx.Client(follow_redirects=True, timeout=8.0) as pp_client:
            resp = pp_client.get(
                "https://api.pullpush.io/reddit/search/submission/",
                params={"q": pp_query, "size": min(16, max_results * 3)},
            )
            if resp.status_code != 200:
                return []
            raw_items = resp.json().get("data", [])
            candidates = []
            for pdata in raw_items:
                if pdata.get("over_18"):
                    continue
                subreddit_raw = pdata.get("subreddit", "")
                if not subreddit_raw or subreddit_raw.startswith("u_"):
                    continue
                title = sanitize_untrusted_text(pdata.get("title", ""), max_chars=300)
                selftext = sanitize_untrusted_text(pdata.get("selftext", ""), max_chars=2500)
                if selftext in ("[deleted]", "[removed]"):
                    selftext = ""
                permalink = pdata.get("permalink", "")
                post_url = f"https://www.reddit.com{permalink}" if permalink else pdata.get("url", "")
                if not title or not post_url:
                    continue

                candidates.append({
                    "id": pdata.get("id", ""),
                    "title": title,
                    "selftext": selftext,
                    "subreddit": f"r/{subreddit_raw}",
                    "post_url": post_url,
                    "score": int(pdata.get("score") or 0),
                    "num_comments": int(pdata.get("num_comments") or 0),
                    "domain": pdata.get("domain", ""),
                    "created_utc": str(pdata.get("created_utc", "")),
                })

            # Rank locally by engagement so top discussions come first
            candidates.sort(key=lambda c: (c["score"] + c["num_comments"] * 2), reverse=True)
            candidates = candidates[:max_results]
            if not candidates:
                return []

            comments_by_id: dict[str, list[str]] = {}
            if include_comments:
                with ThreadPoolExecutor(max_workers=min(4, len(candidates))) as pool:
                    future_map = {
                        pool.submit(
                            _fetch_pullpush_comments,
                            pp_client,
                            c["id"],
                            settings.max_reddit_comments,
                        ): c["id"]
                        for c in candidates if c["id"]
                    }
                    for fut in as_completed(future_map, timeout=8):
                        sid = future_map[fut]
                        try:
                            comments_by_id[sid] = fut.result()
                        except Exception:
                            comments_by_id[sid] = []

            results = []
            for c in candidates:
                comments = comments_by_id.get(c["id"], [])
                parts = [
                    f"Reddit Community Discussion ({c['subreddit']} | score: {c['score']}, comments: {c['num_comments']})",
                    f"Post Title: {c['title']}",
                ]
                if c["domain"] and not c["domain"].startswith("self."):
                    parts.append(f"Linked Source Domain: {c['domain']}")
                if c["selftext"]:
                    parts.append(f"Post Body:\n{c['selftext']}")
                if comments:
                    parts.append("Top Community Reactions:\n" + "\n".join(comments))

                full_text = "\n\n".join(parts)
                if len(full_text) < 70:
                    continue

                results.append({
                    "platform": "reddit",
                    "outlet": f"Reddit {c['subreddit']}",
                    "govt_stance": "mixed_community",
                    "editorial_lean": "community",
                    "title": c["title"],
                    "summary": (c["selftext"] or (comments[0] if comments else c["title"]))[:400],
                    "link": c["post_url"],
                    "published": c["created_utc"],
                    "pre_scraped_text": full_text,
                })
            return results
    except Exception:
        return []


def _search_reddit_rss_fallback(query: str, max_results: int) -> list[dict]:
    """Fallback using Reddit's public RSS search if JSON endpoints are unavailable."""
    encoded = urllib.parse.quote(query)
    url = f"https://www.reddit.com/search.rss?q={encoded}&sort=relevance"
    parsed = feedparser.parse(url, request_headers={"User-Agent": settings.reddit_user_agent})
    if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
        return []

    results = []
    for entry in parsed.entries[:max_results]:
        link = entry.get("link", "")
        title = sanitize_untrusted_text(entry.get("title", ""), max_chars=300)
        summary = sanitize_untrusted_text(_strip_html(entry.get("summary", "")), max_chars=1500)
        subreddit_match = re.search(r"reddit\.com/r/([^/]+)", link)
        subreddit = f"r/{subreddit_match.group(1)}" if subreddit_match else "Reddit"
        full_text = f"Reddit Discussion ({subreddit})\nTitle: {title}\n\n{summary}".strip()
        if len(full_text) < 60:
            continue
        results.append({
            "platform": "reddit",
            "outlet": f"Reddit {subreddit}",
            "govt_stance": "mixed_community",
            "editorial_lean": "community",
            "title": title,
            "summary": summary[:400],
            "link": link,
            "published": entry.get("published", ""),
            "pre_scraped_text": full_text,
        })
    return results


def search_reddit(
    query: str,
    max_results: int | None = None,
    include_comments: bool = True,
) -> list[dict]:
    """
    Search Reddit for posts and top comments related to `query`.
    Tries direct Reddit JSON first, then PullPush API, then Reddit RSS.
    """
    limit = max_results if max_results is not None else settings.max_reddit_results
    encoded = urllib.parse.quote(query)
    search_url = (
        f"https://www.reddit.com/search.json?q={encoded}&sort=relevance&t=all&limit={min(limit * 2, 25)}"
    )
    headers = {"User-Agent": settings.reddit_user_agent, "Accept": "application/json"}

    try:
        with httpx.Client(headers=headers, follow_redirects=True, timeout=4.5) as client:
            resp = client.get(search_url)
            if resp.status_code != 200:
                pullpush_hits = _search_pullpush(client, query, limit, include_comments)
                return pullpush_hits or _search_reddit_rss_fallback(query, limit)

            data = resp.json()
            children = data.get("data", {}).get("children", [])
            candidates = []
            for item in children:
                pdata = item.get("data", {})
                if pdata.get("over_18"):
                    continue
                title = sanitize_untrusted_text(pdata.get("title", ""), max_chars=300)
                selftext = sanitize_untrusted_text(pdata.get("selftext", ""), max_chars=2500)
                subreddit = pdata.get("subreddit_name_prefixed") or f"r/{pdata.get('subreddit', 'news')}"
                permalink = pdata.get("permalink", "")
                post_url = f"https://www.reddit.com{permalink}" if permalink else pdata.get("url", "")
                score = pdata.get("score", 0)
                num_comments = pdata.get("num_comments", 0)
                domain = pdata.get("domain", "")

                if not title or not post_url:
                    continue
                if score < 2 and num_comments < 1 and len(selftext) < 50:
                    continue

                candidates.append({
                    "title": title,
                    "selftext": selftext,
                    "subreddit": subreddit,
                    "permalink": permalink,
                    "post_url": post_url,
                    "score": score,
                    "num_comments": num_comments,
                    "domain": domain,
                    "created_utc": str(pdata.get("created_utc", "")),
                })
                if len(candidates) >= limit:
                    break

            if not candidates:
                pullpush_hits = _search_pullpush(client, query, limit, include_comments)
                return pullpush_hits or _search_reddit_rss_fallback(query, limit)

            comments_by_permalink: dict[str, list[str]] = {}
            if include_comments:
                with ThreadPoolExecutor(max_workers=min(6, len(candidates))) as pool:
                    future_map = {
                        pool.submit(
                            _fetch_post_comments,
                            client,
                            c["permalink"],
                            settings.max_reddit_comments,
                        ): c["permalink"]
                        for c in candidates
                    }
                    for fut in as_completed(future_map, timeout=12):
                        plink = future_map[fut]
                        try:
                            comments_by_permalink[plink] = fut.result()
                        except Exception:
                            comments_by_permalink[plink] = []

            results = []
            for c in candidates:
                comments = comments_by_permalink.get(c["permalink"], [])
                parts = [
                    f"Reddit Community Discussion ({c['subreddit']} | upvotes: {c['score']}, comments: {c['num_comments']})",
                    f"Post Title: {c['title']}",
                ]
                if c["domain"] and not c["domain"].startswith("self."):
                    parts.append(f"Linked Source Domain: {c['domain']}")
                if c["selftext"]:
                    parts.append(f"Post Body:\n{c['selftext']}")
                if comments:
                    parts.append("Top Community Reactions:\n" + "\n".join(comments))

                full_text = "\n\n".join(parts)
                if len(full_text) < 80:
                    continue

                results.append({
                    "platform": "reddit",
                    "outlet": f"Reddit {c['subreddit']}",
                    "govt_stance": "mixed_community",
                    "editorial_lean": "community",
                    "title": c["title"],
                    "summary": (c["selftext"] or (comments[0] if comments else c["title"]))[:400],
                    "link": c["post_url"],
                    "published": c["created_utc"],
                    "pre_scraped_text": full_text,
                })
            return results
    except Exception:
        with httpx.Client(headers=headers, follow_redirects=True, timeout=15.0) as client:
            pullpush_hits = _search_pullpush(client, query, limit, include_comments)
            return pullpush_hits or _search_reddit_rss_fallback(query, limit)
