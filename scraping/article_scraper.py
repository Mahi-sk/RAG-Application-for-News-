"""
Step 2: given a real article URL (already resolved from Google News),
fetch the page and extract clean article text — no ads, nav, comments.

Run directly for a quick sanity check:
    python -m scraping.article_scraper "https://www.bbc.com/news/some-article"
"""

import sys
import trafilatura


def scrape_article(url: str) -> dict:
    """
    Fetch and extract clean text from a single article URL.
    Returns a dict with success flag, text, and any error.
    """
    downloaded = trafilatura.fetch_url(url)

    if downloaded is None:
        return {
            "url": url,
            "success": False,
            "text": None,
            "error": "Could not fetch the page (blocked, dead link, or timeout)",
        }

    text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)

    if not text or len(text.strip()) < 200:
        # Too short to be useful — likely a paywall stub, JS-rendered
        # page trafilatura couldn't parse, or extraction failure.
        return {
            "url": url,
            "success": False,
            "text": text,
            "error": "Extracted text too short — likely paywalled or JS-rendered",
        }

    return {
        "url": url,
        "success": True,
        "text": text,
        "error": None,
    }


def scrape_many(urls: list[str]) -> list[dict]:
    """Scrape multiple articles, one at a time (simple version for now)."""
    results = []
    for url in urls:
        result = scrape_article(url)
        results.append(result)
        status = "OK" if result["success"] else f"FAILED: {result['error']}"
        print(f"[{status}] {url}")
    return results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m scraping.article_scraper <url>")
        sys.exit(1)

    url = sys.argv[1]
    result = scrape_article(url)

    if result["success"]:
        print(f"\nExtracted {len(result['text'])} characters:\n")
        print(result["text"][:1000])
        print("\n... (truncated)")
    else:
        print(f"\nFailed: {result['error']}")