"""
Step 5: Unbiased Multi-Platform News Synthesis & Cross-Platform Bias Audit.

Combines balanced RAG retrieval across News outlets AND Reddit discussions,
evaluates framing bias across sources, and produces a strictly neutral,
fact-grounded breakdown neither in support of nor against any side.
"""

from collections import Counter
import json
import sys

from prompts.system_prompts import UNBIASED_SYNTHESIS_SYSTEM_PROMPT
from rag.llm_client import LLMConfigurationError, invoke_with_system, parse_json_response
from rag.vector_store import retrieve_balanced
from security.guardrails import sanitize_untrusted_text
from storage.db import get_articles_for_query


def compute_coverage_stats(articles: list[dict]) -> dict:
    """Compute deterministic platform & reference-bias coverage counts."""
    platform_counts = Counter()
    stance_counts = Counter()
    outlets_seen: list[dict] = []
    seen_names: set[str] = set()

    for a in articles:
        platform = a.get("platform") or "news"
        outlet = a.get("outlet") or "Unknown"
        govt_stance = a.get("govt_stance") or "unknown"
        editorial_lean = a.get("editorial_lean") or "unknown"

        platform_counts[platform] += 1
        stance_counts[govt_stance] += 1

        if outlet not in seen_names:
            seen_names.add(outlet)
            outlets_seen.append({
                "outlet": outlet,
                "platform": platform,
                "govt_stance": govt_stance,
                "editorial_lean": editorial_lean,
                "title": a.get("title") or "",
                "url": a.get("url") or "",
            })

    return {
        "total_articles": len(articles),
        "news_count": platform_counts.get("news", 0),
        "reddit_count": platform_counts.get("reddit", 0),
        "unique_sources": len(outlets_seen),
        "stance_distribution": dict(stance_counts),
        "sources": outlets_seen,
    }


def get_balanced_context(query: str, original_query: str) -> list[dict]:
    return retrieve_balanced(
        query_text=query,
        original_query=original_query,
        max_chunks_per_outlet=3,
        total_candidates=60,
        max_total=24,
    )


def build_prompt(query: str, chunks: list[dict], coverage_stats: dict) -> str:
    sources_block = ""
    for i, c in enumerate(chunks, 1):
        m = c["metadata"]
        platform = m.get("platform", "news")
        safe_excerpt = sanitize_untrusted_text(c["text"], max_chars=1200)
        sources_block += (
            f"\n[Source {i} | Platform: {platform} | Outlet: {m.get('outlet', 'Unknown')} "
            f"| Reference Label: {m.get('govt_stance', 'unknown')}/{m.get('editorial_lean', 'unknown')} "
            f"| Title: {m.get('title', '')}]\n"
            f"{safe_excerpt}\n"
        )

    return f"""Analyze multi-platform coverage for the news topic: "{query}"

Coverage summary: {coverage_stats['news_count']} news articles and {coverage_stats['reddit_count']} Reddit discussions across {coverage_stats['unique_sources']} unique sources.

<retrieved_sources>
{sources_block}
</retrieved_sources>

Produce a JSON object with EXACTLY this structure (no markdown fences, raw JSON only):

{{
  "summary": "2-3 sentence strictly neutral TL;DR overview of the event.",
  "unbiased_story": "2-3 cohesive paragraphs explaining the full story in strictly neutral, non-judgmental wording (neither in support nor against), with inline source citations like [The Hindu] or [Reddit r/india].",
  "agreed_facts": [
    "Fact reported consistently across multiple independent news outlets [Outlet1, Outlet2]"
  ],
  "disputed_or_partial_claims": [
    "Claim made by only one side or disputed across outlets, with attribution"
  ],
  "framing_differences": [
    "How different outlets or Reddit framed the exact same event differently (word choice, emphasis, or omissions)"
  ],
  "perspectives": {{
    "government_or_official_stand": "Neutral summary of the official/government position as reported in sources (or note if not applicable/covered).",
    "opposition_or_critics_stand": "Neutral summary of critics', affected groups', or opposition arguments as reported in sources.",
    "reddit_community_pulse": "Neutral summary of major themes and sentiments discussed on Reddit (clearly framed as public discussion, or state if no Reddit data was available)."
  }},
  "bias_analysis": {{
    "overall_assessment": "2-3 sentences evaluating the bias spectrum across the retrieved platforms and whether coverage leans heavily one way.",
    "platform_breakdown": [
      {{
        "source": "Outlet or Reddit subreddit name",
        "platform": "news or reddit",
        "observed_tone": "neutral | supportive | critical | polarized | mixed",
        "framing_note": "1 sentence on what angle this source emphasized"
      }}
    ],
    "loaded_language_examples": [
      {{
        "source": "Outlet name",
        "loaded_phrase": "Example of emotionally charged framing if observed",
        "neutral_alternative": "How to state the underlying fact neutrally"
      }}
    ]
  }},
  "glossary": {{
    "Key Term": "Clear, neutral definition"
  }},
  "suggested_questions": [
    "What was the government's official stand on this?",
    "What arguments did critics or the opposition raise?",
    "How did Reddit users react compared to mainstream outlets?"
  ]
}}"""


def explain(query: str) -> dict:
    articles = get_articles_for_query(query, only_successful=True)
    chunks = get_balanced_context(query, original_query=query)
    if not chunks:
        return {
            "error": f"No indexed chunks found for '{query}'. Run ingestion and indexing first."
        }

    coverage_stats = compute_coverage_stats(articles)
    prompt = build_prompt(query, chunks, coverage_stats)

    try:
        raw_text = invoke_with_system(UNBIASED_SYNTHESIS_SYSTEM_PROMPT, prompt, timeout=90, temperature=0.2)
    except LLMConfigurationError as exc:
        return {"error": str(exc), "coverage_stats": coverage_stats}
    except Exception as exc:
        return {"error": f"LLM synthesis failed: {exc}", "coverage_stats": coverage_stats}

    parsed = parse_json_response(raw_text)
    if "error" in parsed:
        parsed["coverage_stats"] = coverage_stats
        return parsed

    parsed["coverage_stats"] = coverage_stats
    return parsed


if __name__ == "__main__":
    target_query = " ".join(sys.argv[1:]) or "India news"
    res = explain(target_query)
    print(json.dumps(res, indent=2, ensure_ascii=False))
