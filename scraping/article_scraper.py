"""
Step 2: SSRF-safe article scraping using trafilatura + indirect-injection sanitization.
Supports both single-URL scraping and fast concurrent batch scraping.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import sys
import trafilatura

from security.guardrails import sanitize_untrusted_text
from security.url_validator import validate_external_url


def scrape_article(url: str) -> dict:
    """
    Validate URL (SSRF check), fetch and extract clean text from a single URL,
    and sanitize extracted text against indirect prompt injection.
    """
    is_safe, block_reason = validate_external_url(url)
    if not is_safe:
        return {
            "url": url,
            "success": False,
            "text": None,
            "error": f"Blocked unsafe URL: {block_reason}",
        }

    try:
        downloaded = trafilatura.fetch_url(url)
    except Exception as exc:
        return {
            "url": url,
            "success": False,
            "text": None,
            "error": f"Fetch error: {exc}",
        }

    if downloaded is None:
        return {
            "url": url,
            "success": False,
            "text": None,
            "error": "Could not fetch the page (blocked, dead link, or timeout)",
        }

    text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
    if not text or len(text.strip()) < 200:
        return {
            "url": url,
            "success": False,
            "text": text,
            "error": "Extracted text too short — likely paywalled or JS-rendered",
        }

    cleaned_text = sanitize_untrusted_text(text, max_chars=12000)
    return {
        "url": url,
        "success": True,
        "text": cleaned_text,
        "error": None,
    }


def scrape_many(urls: list[str], max_workers: int = 8) -> list[dict]:
    """Scrape multiple URLs concurrently while preserving input order."""
    if not urls:
        return []
    results: list[dict | None] = [None] * len(urls)
    with ThreadPoolExecutor(max_workers=min(max_workers, len(urls))) as executor:
        future_to_idx = {executor.submit(scrape_article, url): i for i, url in enumerate(urls)}
        try:
            for future in as_completed(future_to_idx, timeout=45):
                idx = future_to_idx[future]
                try:
                    results[idx] = future.result()
                except Exception as exc:
                    results[idx] = {
                        "url": urls[idx],
                        "success": False,
                        "text": None,
                        "error": str(exc),
                    }
        except TimeoutError:
            pass

    for idx, item in enumerate(results):
        if item is None:
            results[idx] = {
                "url": urls[idx],
                "success": False,
                "text": None,
                "error": "Scraping timed out",
            }
    return results  # type: ignore[return-value]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m scraping.article_scraper <url>")
        sys.exit(1)

    target_url = sys.argv[1]
    res = scrape_article(target_url)
    if res["success"]:
        print(f"\nExtracted {len(res['text'])} characters:\n{res['text'][:1000]}\n...")
    else:
        print(f"\nFailed: {res['error']}")
