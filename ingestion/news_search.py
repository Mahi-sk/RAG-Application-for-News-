"""
Query-based news search via Google News RSS + URL resolution.
"""

import sys
import time
import urllib.parse
import feedparser
from config.outlets import match_outlet_bias

try:
    from googlenewsdecoder import gnewsdecoder as _gnewsdecoder
except ImportError:
    _gnewsdecoder = None

try:
    from googlenewsdecoder import new_decoderv1 as _legacy_decoder
except ImportError:
    _legacy_decoder = None

DECODE_TIMEOUT_SECONDS = 6.0


def _match_bias(source_name: str) -> dict:
    return match_outlet_bias(source_name, platform="news")


def _resolve_real_url(google_news_link: str) -> str:
    """Resolve a single Google News redirect URL to the publisher URL."""
    try:
        if _gnewsdecoder is not None:
            result = _gnewsdecoder(google_news_link, timeout=DECODE_TIMEOUT_SECONDS)
            if isinstance(result, dict) and (result.get("success") or result.get("status")):
                return result.get("decoded_url") or google_news_link
        elif _legacy_decoder is not None:
            result = _legacy_decoder(google_news_link)
            if isinstance(result, dict) and result.get("status"):
                return result.get("decoded_url") or google_news_link
    except Exception:
        pass
    return google_news_link


def _resolve_urls_batch(raw_entries: list[dict]) -> None:
    """Resolve all Google News URLs cleanly (batch when supported, else individual)."""
    if not raw_entries:
        return
    links = [e["google_news_link"] for e in raw_entries]
    if _gnewsdecoder is not None:
        try:
            decoded_list = _gnewsdecoder(links, timeout=DECODE_TIMEOUT_SECONDS)
            if isinstance(decoded_list, list) and len(decoded_list) == len(raw_entries):
                for entry, res in zip(raw_entries, decoded_list):
                    if isinstance(res, dict) and (res.get("success") or res.get("status")) and res.get("decoded_url"):
                        entry["link"] = res["decoded_url"]
                    else:
                        entry["link"] = entry["google_news_link"]
                return
        except Exception:
            pass

    for entry in raw_entries:
        entry["link"] = _resolve_real_url(entry["google_news_link"])


def search_news(
    query: str,
    region: str = "IN",
    language: str = "en",
    max_results: int = 30,
    resolve_urls: bool = True,
) -> list[dict]:
    """
    Search for news articles matching `query` across many outlets,
    including older/past coverage.
    """
    encoded_query = urllib.parse.quote(query)
    url = (
        f"https://news.google.com/rss/search?q={encoded_query}"
        f"&hl={language}-{region}&gl={region}&ceid={region}:{language}"
    )

    parsed = feedparser.parse(url)
    if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
        print(f"[WARN] Search feed failed to parse: {parsed.bozo_exception}")
        return []

    raw_entries = []
    for entry in parsed.entries[:max_results]:
        source_name = (
            entry.get("source", {}).get("title", "Unknown")
            if hasattr(entry, "source")
            else "Unknown"
        )
        bias = _match_bias(source_name)
        raw_entries.append({
            "platform": "news",
            "outlet": source_name,
            "govt_stance": bias["govt_stance"],
            "editorial_lean": bias["editorial_lean"],
            "title": entry.get("title", ""),
            "summary": entry.get("summary", ""),
            "google_news_link": entry.get("link", ""),
            "published": entry.get("published", ""),
        })

    if resolve_urls and raw_entries:
        _resolve_urls_batch(raw_entries)
    else:
        for entry in raw_entries:
            entry["link"] = entry["google_news_link"]

    return raw_entries


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"
    print(f"Searching for: '{query}'\n")
    start = time.time()
    results = search_news(query)
    print(f"Found {len(results)} articles in {time.time() - start:.1f}s.\n")
