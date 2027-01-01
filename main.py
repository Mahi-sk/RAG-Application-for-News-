"""
Unified CLI Chatbot entry point for News Lens.

Supports natural-language topic descriptions (uses query analyzer + guardrails),
multi-platform News + Reddit fetching, unbiased synthesis + bias audit,
and interactive follow-up Q&A.

Run:
    python main.py
"""

import sys
from ingestion.aggregator import ingest_multi_platform
from rag.chat import chat_with_citations
from rag.compare_chain import compare
from rag.explain_chain import explain
from rag.query_analyzer import analyze_user_input
from rag.vector_store import index_query
from storage.db import get_articles_for_query, init_db


def print_explanation(result: dict):
    if "error" in result:
        print(f"Error: {result['error']}")
        return

    stats = result.get("coverage_stats", {})
    if stats:
        print(
            f"\n[Coverage: {stats.get('news_count', 0)} news articles, "
            f"{stats.get('reddit_count', 0)} Reddit discussions across "
            f"{stats.get('unique_sources', 0)} sources]"
        )

    print("\n" + "=" * 60)
    print("UNBIASED NEWS BRIEF")
    print("=" * 60)
    print(result.get("unbiased_story") or result.get("summary", ""))

    perspectives = result.get("perspectives", {})
    if perspectives:
        print("\n" + "=" * 60)
        print("KEY PERSPECTIVES")
        print("=" * 60)
        if perspectives.get("government_or_official_stand"):
            print(f"Government / Official Stand:\n  {perspectives['government_or_official_stand']}\n")
        if perspectives.get("opposition_or_critics_stand"):
            print(f"Critics / Opposition Stand:\n  {perspectives['opposition_or_critics_stand']}\n")
        if perspectives.get("reddit_community_pulse"):
            print(f"Reddit Community Pulse:\n  {perspectives['reddit_community_pulse']}\n")

    bias = result.get("bias_analysis", {})
    if bias.get("overall_assessment"):
        print("=" * 60)
        print("CROSS-PLATFORM BIAS AUDIT")
        print("=" * 60)
        print(bias["overall_assessment"])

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


def run_chat(query: str):
    index_query(query)
    print(f"\nChatting about: '{query}'. Ask follow-up or counter-questions ('back' to change topic).\n")
    history = []
    while True:
        question = input("You: ").strip()
        if question.lower() in ("back", "exit", "quit"):
            break
        if question.lower() == "/compare":
            res = compare(query)
            print("\nPositive framing:", res.get("positive", {}).get("summary", ""))
            print("Negative framing:", res.get("negative", {}).get("summary", ""))
            continue
        if not question:
            continue

        print("Thinking...")
        res = chat_with_citations(question, query, history)
        print(f"\nAssistant: {res['answer']}\n")
        if res.get("citations"):
            sources_str = ", ".join(c["outlet"] for c in res["citations"][:5])
            print(f"  Sources used: {sources_str}\n")
        if not res.get("blocked"):
            history.append({"question": question, "answer": res["answer"]})


def main_menu():
    init_db()
    print("=" * 60)
    print("NEWS LENS — Unbiased Multi-Platform News Chatbot")
    print("Tip: For the friendly web UI, run: uvicorn api:app --reload")
    print("=" * 60)

    while True:
        raw_input = input("\nTell me what news you heard about (or 'quit'): ").strip()
        if raw_input.lower() in ("quit", "exit"):
            break
        if not raw_input:
            continue

        analysis = analyze_user_input(raw_input)
        if analysis.get("blocked"):
            print(f"[Security Notice] {analysis.get('reason')}")
            continue
        if analysis.get("intent") in ("greeting_or_help", "off_topic"):
            print("Share any news event or rough details you heard, and I'll gather News + Reddit coverage!")
            continue

        query = analysis["search_query"]
        print(f"Extracted search topic: '{query}'")

        existing = get_articles_for_query(query, only_successful=True)
        if existing:
            choice = input(f"Found {len(existing)} cached sources. Use cache or refetch? [use/refetch]: ").strip().lower()
            if choice == "refetch":
                ingest_multi_platform(query)
        else:
            print("Fetching across Google News, outlet RSS, and Reddit...")
            summary = ingest_multi_platform(query)
            print(f"Collected {summary['stored_count']} readable sources.")

        if not get_articles_for_query(query, only_successful=True):
            print("Could not find readable coverage. Try different keywords.")
            continue

        index_query(query)
        print("\nSynthesizing unbiased brief and checking cross-platform bias...")
        brief = explain(query)
        print_explanation(brief)
        run_chat(query)


if __name__ == "__main__":
    main_menu()
