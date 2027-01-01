"""
Standalone multi-platform ingestion pipeline (Google News + Direct RSS + Reddit).

Run:
    python pipeline.py "India farm bill protests 2020"
"""

import sys
from ingestion.aggregator import ingest_multi_platform
from rag.vector_store import index_query
from storage.db import init_db


def run_pipeline(query: str, max_results: int = 15, include_reddit: bool = True) -> int:
    init_db()
    print(f"Searching News outlets and Reddit for: '{query}'...")
    summary = ingest_multi_platform(
        query,
        max_news=max_results,
        include_reddit=include_reddit,
    )
    print(
        f"Discovered {summary['news_candidates']} news candidates and "
        f"{summary['reddit_candidates']} Reddit discussions."
    )
    print(f"Stored {summary['stored_count']} readable sources ({summary['failed_scrapes']} scrapes skipped/failed).")
    chunks = index_query(query)
    print(f"Indexed {chunks} sanitized chunks into Chroma.")
    return summary["stored_count"]


if __name__ == "__main__":
    user_query = " ".join(sys.argv[1:]) or "India news"
    run_pipeline(user_query)
