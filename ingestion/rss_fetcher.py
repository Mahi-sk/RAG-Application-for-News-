"""
Step 1 of the pipeline: fetch latest article stubs from all configured
Indian outlets via RSS. Returns a flat list of dicts — no full article
text yet, that's Step 2 (scraping).

Run directly for a quick sanity check:
    python -m ingestion.rss_fetcher
"""

import feedparser
from config.outlets import OUTLETS


def fetch_all(limit_per_outlet: int = 15) -> list[dict]:
    """Fetch recent article stubs from every outlet in OUTLETS."""
    articles = []

    for outlet_name, meta in OUTLETS.items():
        parsed = feedparser.parse(meta["rss"])

        if parsed.bozo:
            # feed failed to parse (dead URL, redirect, blocked, etc.)
            print(f"[WARN] Could not parse feed for {outlet_name}: {parsed.bozo_exception}")
            continue

        for entry in parsed.entries[:limit_per_outlet]:
            articles.append({
                "outlet": outlet_name,
                "govt_stance": meta["govt_stance"],
                "editorial_lean": meta["editorial_lean"],
                "title": entry.get("title", ""),
                "summary": entry.get("summary", ""),
                "link": entry.get("link", ""),
                "published": entry.get("published", ""),
            })

    return articles


if __name__ == "__main__":
    results = fetch_all()
    print(f"\nFetched {len(results)} articles total from {len(OUTLETS)} outlets.\n")

    # Show a per-outlet breakdown so you can verify every outlet actually worked,
    # not just whichever one happens to come first in the list.
    seen_outlets = set()
    for a in results:
        if a["outlet"] not in seen_outlets:
            seen_outlets.add(a["outlet"])
            print(f"[{a['outlet']}] {a['title']}")
            print(f"   -> {a['link']}\n")

    print(f"Outlets represented in preview: {len(seen_outlets)} / {len(OUTLETS)}")
