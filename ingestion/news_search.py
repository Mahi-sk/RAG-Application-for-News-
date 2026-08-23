"""
Query-based news search — this is what handles a USER'S SEARCH, including
past events, unlike rss_fetcher.py which only ever sees each outlet's
current ~15-50 latest items.

Uses Google News' public search RSS endpoint (free, no key). This searches
across many outlets at once and can surface older articles, not just
what's live right now.

Run directly for a quick sanity check:
    python -m ingestion.news_search "farm bill protests"
"""

import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import feedparser
from googlenewsdecoder import new_decoderv1
from config.outlets import OUTLETS

# How long to wait for a single URL decode before giving up on it and
# falling back to the raw Google link. Without this, one slow/stuck
# request can hold up the entire batch even though the others finished.
DECODE_TIMEOUT_SECONDS = 4


def _match_bias(source_name: str) -> dict:
    """
    Try to match a Google News source name (e.g. 'The Hindu') to our
    OUTLETS bias registry. Falls back to 'unknown' if we don't have
    that outlet tagged — better to be honest about missing data than
    guess a label.
    """
    for outlet_name, meta in OUTLETS.items():
        if outlet_name.lower() in source_name.lower() or source_name.lower() in outlet_name.lower():
            return {
                "govt_stance": meta["govt_stance"],
                "editorial_lean": meta["editorial_lean"],
            }
    return {"govt_stance": "unknown", "editorial_lean": "unknown"}


def _resolve_real_url(google_news_link: str) -> str:
    """
    Google News RSS links are redirect-encoded, not the real article URL.
    Decode them to get the actual publisher URL (needed for Step 2 scraping).
    Falls back to the original link if decoding fails for any reason.
    """
    try:
        result = new_decoderv1(google_news_link)
        if result.get("status"):
            return result["decoded_url"]
    except Exception as e:
        print(f"[WARN] Could not decode URL: {e}")
    return google_news_link


def search_news(query: str, region: str = "IN", language: str = "en", max_results: int = 30, resolve_urls: bool = True) -> list[dict]:
    """
    Search for news articles matching `query` across many outlets,
    including older/past coverage — not just what's currently live.
    """
    encoded_query = urllib.parse.quote(query)
    url = (
        f"https://news.google.com/rss/search?q={encoded_query}"
        f"&hl={language}-{region}&gl={region}&ceid={region}:{language}"
    )

    parsed = feedparser.parse(url)

    if parsed.bozo:
        print(f"[WARN] Search feed failed to parse: {parsed.bozo_exception}")
        return []

    # Build entries first (fast, local), then resolve all URLs concurrently
    # (slow, network-bound) instead of one-by-one — this is what was making
    # the search feel slow before.
    raw_entries = []
    for entry in parsed.entries[:max_results]:
        source_name = entry.get("source", {}).get("title", "Unknown") if hasattr(entry, "source") else "Unknown"
        bias = _match_bias(source_name)
        raw_entries.append({
            "outlet": source_name,
            "govt_stance": bias["govt_stance"],
            "editorial_lean": bias["editorial_lean"],
            "title": entry.get("title", ""),
            "summary": entry.get("summary", ""),
            "google_news_link": entry.get("link", ""),
            "published": entry.get("published", ""),
        })

    if resolve_urls:
        # Submit all decode jobs at once, then collect results as they finish
        # (not in submission order) — and give up individually on any that
        # take too long, rather than letting one straggler block the batch.
        with ThreadPoolExecutor(max_workers=30) as executor:
            future_to_entry = {
                executor.submit(_resolve_real_url, e["google_news_link"]): e
                for e in raw_entries
            }
            for future in as_completed(future_to_entry, timeout=DECODE_TIMEOUT_SECONDS * 3):
                entry = future_to_entry[future]
                try:
                    entry["link"] = future.result(timeout=DECODE_TIMEOUT_SECONDS)
                except Exception:
                    # Timed out or failed — fall back to the original link
                    # rather than losing the article entirely.
                    entry["link"] = entry["google_news_link"]
    else:
        for e in raw_entries:
            e["link"] = e["google_news_link"]

    return raw_entries


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"
    print(f"Searching for: '{query}'\n")

    start = time.time()
    results = search_news(query)
    elapsed = time.time() - start
    print(f"Found {len(results)} articles in {elapsed:.1f}s.\n")

    for r in results[:15]:
        bias_tag = f"{r['govt_stance']}/{r['editorial_lean']}"
        print(f"[{r['outlet']}] ({bias_tag}) {r['title']}")
        print(f"   published: {r['published']}")
        print(f"   -> {r['link']}\n")