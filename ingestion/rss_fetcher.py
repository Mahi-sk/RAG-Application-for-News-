"""
Direct RSS fetcher for configured Indian outlets.

Supports both fetching latest items (`fetch_all`) and keyword-filtered search
across direct outlet feeds (`search_direct_rss`) so fresh stories from diverse
bias categories are always represented even if Google News omits an outlet.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import feedparser
from config.outlets import OUTLETS


def _fetch_single_outlet(outlet_name: str, meta: dict, limit_per_outlet: int) -> list[dict]:
    items = []
    try:
        parsed = feedparser.parse(meta["rss"])
        if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
            return items
        for entry in parsed.entries[:limit_per_outlet]:
            items.append({
                "platform": "news",
                "outlet": outlet_name,
                "govt_stance": meta["govt_stance"],
                "editorial_lean": meta["editorial_lean"],
                "title": entry.get("title", ""),
                "summary": entry.get("summary", ""),
                "link": entry.get("link", ""),
                "published": entry.get("published", ""),
            })
    except Exception as exc:
        print(f"[WARN] Direct RSS error for {outlet_name}: {exc}")
    return items


def fetch_all(limit_per_outlet: int = 15) -> list[dict]:
    """Fetch recent article stubs concurrently from every outlet in OUTLETS."""
    articles: list[dict] = []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(OUTLETS)))) as executor:
        futures = [
            executor.submit(_fetch_single_outlet, name, meta, limit_per_outlet)
            for name, meta in OUTLETS.items()
        ]
        for fut in as_completed(futures, timeout=15):
            try:
                articles.extend(fut.result())
            except Exception:
                pass
    return articles


def search_direct_rss(query: str, max_results: int = 8) -> list[dict]:
    """
    Filter recent direct RSS items matching keywords from `query`.
    Useful for recent/breaking topics across the configured outlet spectrum.
    """
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]{3,}", query)]
    if not tokens:
        return []

    all_items = fetch_all(limit_per_outlet=12)
    scored: list[tuple[int, dict]] = []
    for item in all_items:
        haystack = f"{item.get('title', '')} {item.get('summary', '')}".lower()
        hits = sum(1 for tok in set(tokens) if tok in haystack)
        if hits >= min(2, len(set(tokens))):
            scored.append((hits, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:max_results]]


if __name__ == "__main__":
    results = fetch_all()
    print(f"\nFetched {len(results)} articles total from {len(OUTLETS)} outlets.\n")
