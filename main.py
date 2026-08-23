"""
Unified entry point for News Lens. Ties search/scrape/store + explain/
chat/compare into one guided flow, so you don't need to remember
separate commands or retype the exact query string each time.

Run:
    python main.py
"""

import sys
from storage.db import get_articles_for_query, init_db
from ingestion.news_search import search_news
from scraping.article_scraper import scrape_article
from storage.db import save_article
from rag.vector_store import index_query
from rag.explain_chain import explain
from rag.chat import chat_once
from rag.compare_chain import compare


def run_pipeline(query: str, max_results: int = 15):
    """Search, scrape, and store articles for a query."""
    print(f"\nSearching for: '{query}'...")
    search_results = search_news(query, max_results=max_results)
    print(f"Found {len(search_results)} articles.\n")

    print("Scraping full text...")
    success_count = 0
    for i, result in enumerate(search_results, 1):
        scrape_result = scrape_article(result["link"])
        save_article(query, result, scrape_result)
        status = "OK" if scrape_result["success"] else f"FAILED ({scrape_result['error']})"
        if scrape_result["success"]:
            success_count += 1
        print(f"  [{i}/{len(search_results)}] [{status}] {result['outlet']}: {result['title'][:60]}")

    print(f"\n{success_count} articles successfully scraped and stored.\n")
    return success_count


def ensure_data(query: str) -> bool:
    """
    Check if we already have data for this query. If not, run the
    pipeline. Returns True if usable data exists afterward.
    """
    existing = get_articles_for_query(query, only_successful=True)
    if existing:
        print(f"\nFound {len(existing)} already-stored articles for '{query}'.")
        choice = input("Use existing data, or re-fetch fresh? [use/refetch] (default: use): ").strip().lower()
        if choice == "refetch":
            run_pipeline(query)
    else:
        print(f"\nNo stored data for '{query}' yet — fetching now.")
        run_pipeline(query)

    existing = get_articles_for_query(query, only_successful=True)
    return len(existing) > 0


def run_explain(query: str):
    print("\nIndexing for retrieval (needed for explain mode)...")
    index_query(query)
    print("\nGenerating explanation...\n")
    result = explain(query)
    print_explanation(result)


def print_explanation(result: dict):
    if "error" in result:
        print(f"Error: {result['error']}")
        return
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(result.get("summary", ""))

    print("\n" + "=" * 60)
    print("AGREED FACTS")
    print("=" * 60)
    for fact in result.get("agreed_facts", []):
        print(f"  - {fact}")

    print("\n" + "=" * 60)
    print("DISPUTED / PARTIAL CLAIMS")
    print("=" * 60)
    for claim in result.get("disputed_or_partial_claims", []):
        print(f"  - {claim}")

    print("\n" + "=" * 60)
    print("FRAMING DIFFERENCES")
    print("=" * 60)
    for diff in result.get("framing_differences", []):
        print(f"  - {diff}")

    print("\n" + "=" * 60)
    print("GLOSSARY")
    print("=" * 60)
    for term, definition in result.get("glossary", {}).items():
        print(f"  {term}: {definition}")


def run_chat(query: str):
    print("\nIndexing for retrieval (needed for chat mode)...")
    index_query(query)
    print(f"\nChatting about: '{query}'. Type your questions, or 'back' to return to the menu.\n")

    history = []
    while True:
        question = input("You: ").strip()
        if question.lower() in ("back", "exit", "quit"):
            break
        if not question:
            continue

        print("Thinking...")
        answer = chat_once(question, query, history)
        print(f"\nAssistant: {answer}\n")
        history.append({"question": question, "answer": answer})


def run_compare(query: str):
    print("\nRunning comparison (no indexing needed for this mode)...\n")
    result = compare(query)
    if "error" in result:
        print(f"Error: {result['error']}")
        return

    print("\n" + "=" * 60)
    print("POSITIVE / FAVORABLE SIDE")
    print("=" * 60)
    print(result["positive"].get("summary", ""))
    for point in result["positive"].get("key_points", []):
        print(f"  + {point}")

    print("\n" + "=" * 60)
    print("NEGATIVE / CRITICAL SIDE")
    print("=" * 60)
    print(result["negative"].get("summary", ""))
    for point in result["negative"].get("key_points", []):
        print(f"  - {point}")

    print("\n" + "=" * 60)
    print("DIFF")
    print("=" * 60)
    diff = result.get("diff", {})
    print("Shared ground:")
    for item in diff.get("shared_ground", []):
        print(f"  = {item}")
    print("Positive-only points:")
    for item in diff.get("positive_only_points", []):
        print(f"  + {item}")
    print("Negative-only points:")
    for item in diff.get("negative_only_points", []):
        print(f"  - {item}")


def main_menu():
    init_db()
    print("=" * 60)
    print("NEWS LENS")
    print("=" * 60)

    while True:
        query = input("\nWhat news topic do you want to explore? (or 'quit' to exit): ").strip()
        if query.lower() == "quit":
            break
        if not query:
            continue

        if not ensure_data(query):
            print("Could not get any usable articles for this query. Try a different search.")
            continue

        while True:
            print(f"\n--- Topic: '{query}' ---")
            print("1. Explain (structured summary)")
            print("2. Chat (ask follow-up questions)")
            print("3. Compare (positive vs negative)")
            print("4. Search a different topic")
            print("5. Quit")
            choice = input("Choose an option: ").strip()

            if choice == "1":
                run_explain(query)
            elif choice == "2":
                run_chat(query)
            elif choice == "3":
                run_compare(query)
            elif choice == "4":
                break
            elif choice == "5":
                sys.exit(0)
            else:
                print("Invalid choice, try again.")


if __name__ == "__main__":
    main_menu()