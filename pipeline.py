"""
Ties together search -> scrape -> store into one command.

Run:
    python pipeline.py "India farm bill protests 2020"
"""

import sys
from ingestion.news_search import search_news
from scraping.article_scraper import scrape_article
from storage.db import init_db, save_article, get_articles_for_query


def run_pipeline(query: str, max_results: int = 15):
    init_db()

    print(f"Searching for: '{query}'...")
    search_results = search_news(query, max_results=max_results)
    print(f"Found {len(search_results)} articles.\n")

    print("Scraping full text...")
    for i, result in enumerate(search_results, 1):
        scrape_result = scrape_article(result["link"])
        save_article(query, result, scrape_result)
        status = "OK" if scrape_result["success"] else f"FAILED ({scrape_result['error']})"
        print(f"  [{i}/{len(search_results)}] [{status}] {result['outlet']}: {result['title'][:60]}")

    saved = get_articles_for_query(query)
    print(f"\n{len(saved)} articles successfully scraped and stored for this query.")


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"
    run_pipeline(query)