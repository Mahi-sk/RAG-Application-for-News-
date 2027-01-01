"""
Multi-platform news & community aggregator.

Runs Google News RSS, direct outlet RSS keyword search, and Reddit search
concurrently with strict per-stage timeouts, deduplicates URLs/titles, scrapes
news articles in parallel, and persists everything to SQLite cleanly.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

from config.settings import settings
from ingestion.news_search import search_news
from ingestion.reddit_search import search_reddit
from ingestion.rss_fetcher import search_direct_rss
from scraping.article_scraper import scrape_article
from security.guardrails import sanitize_untrusted_text
from storage.db import save_article


def _normalize_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    return f"{parsed.netloc.lower()}{parsed.path.rstrip('/')}".lower()


def _deduplicate_results(items: list[dict]) -> list[dict]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique: list[dict] = []
    for item in items:
        norm_url = _normalize_url(item.get("link", ""))
        norm_title = " ".join((item.get("title") or "").lower().split())[:90]
        if norm_url and norm_url in seen_urls:
            continue
        if norm_title and norm_title in seen_titles:
            continue
        if norm_url:
            seen_urls.add(norm_url)
        if norm_title:
            seen_titles.add(norm_title)
        unique.append(item)
    return unique


def ingest_multi_platform(
    query: str,
    topic_key: str | None = None,
    max_news: int | None = None,
    max_reddit: int | None = None,
    include_reddit: bool = True,
) -> dict:
    """
    Fetch articles across Google News, direct RSS feeds, and Reddit, scrape
    full article bodies concurrently, and save to SQLite under `topic_key or query`.
    """
    store_key = topic_key or query
    news_limit = max_news if max_news is not None else settings.max_news_results
    reddit_limit = max_reddit if max_reddit is not None else settings.max_reddit_results

    with ThreadPoolExecutor(max_workers=3) as executor:
        news_fut = executor.submit(search_news, query, max_results=news_limit)
        rss_fut = executor.submit(search_direct_rss, query, max_results=6)
        reddit_fut = (
            executor.submit(search_reddit, query, max_results=reddit_limit)
            if include_reddit
            else None
        )

        try:
            news_items = news_fut.result(timeout=15)
        except Exception:
            news_items = []
        try:
            rss_items = rss_fut.result(timeout=12)
        except Exception:
            rss_items = []
        if reddit_fut is not None:
            try:
                reddit_items = reddit_fut.result(timeout=16)
            except Exception:
                reddit_items = []
        else:
            reddit_items = []

    combined_news = _deduplicate_results(rss_items + news_items)
    combined_reddit = _deduplicate_results(reddit_items)

    stored_articles: list[dict] = []
    failed_count = 0

    # Scrape news URLs concurrently with a bounded overall wait so slow hosts don't stall chat
    processed: list[tuple[dict, dict]] = []
    if combined_news:
        with ThreadPoolExecutor(max_workers=min(10, len(combined_news))) as scrape_pool:
            future_to_item = {
                scrape_pool.submit(scrape_article, item.get("link", "")): item
                for item in combined_news
            }
            try:
                for fut in as_completed(future_to_item, timeout=16):
                    item = future_to_item[fut]
                    try:
                        scrape_res = fut.result(timeout=2)
                    except Exception as exc:
                        scrape_res = {"url": item.get("link", ""), "success": False, "text": None, "error": str(exc)}
                    processed.append((item, scrape_res))
            except TimeoutError:
                pass

    for item, scrape_res in processed:
        save_article(store_key, item, scrape_res)
        if scrape_res["success"]:
            stored_articles.append({
                "platform": "news",
                "outlet": item["outlet"],
                "govt_stance": item["govt_stance"],
                "editorial_lean": item["editorial_lean"],
                "title": item["title"],
                "url": item["link"],
            })
        else:
            failed_count += 1

    # Save pre-extracted Reddit discussions directly
    for r_item in combined_reddit:
        text = sanitize_untrusted_text(r_item.get("pre_scraped_text", ""), max_chars=8000)
        scrape_res = {
            "url": r_item.get("link", ""),
            "success": bool(text and len(text) >= 60),
            "text": text,
            "error": None if text else "Empty Reddit post",
        }
        save_article(store_key, r_item, scrape_res)
        if scrape_res["success"]:
            stored_articles.append({
                "platform": "reddit",
                "outlet": r_item["outlet"],
                "govt_stance": r_item["govt_stance"],
                "editorial_lean": r_item["editorial_lean"],
                "title": r_item["title"],
                "url": r_item["link"],
            })

    return {
        "query": store_key,
        "news_candidates": len(combined_news),
        "reddit_candidates": len(combined_reddit),
        "stored_count": len(stored_articles),
        "failed_scrapes": failed_count,
        "articles": stored_articles,
    }
