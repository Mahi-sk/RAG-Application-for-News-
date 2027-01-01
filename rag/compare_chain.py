"""
Step 7: Parallel positive vs negative framing comparison across News & Reddit,
plus a shared-ground / divergence diff.
"""

import json
import sys
import time
from langchain_core.runnables import RunnableLambda, RunnableParallel

from prompts.system_prompts import COMPARE_SYSTEM_PROMPT
from rag.llm_client import LLMConfigurationError, invoke_with_system, parse_json_response
from security.guardrails import sanitize_untrusted_text
from storage.db import get_articles_for_query, init_db

MAX_ARTICLES = 15


def build_sources_block(articles: list[dict]) -> str:
    block = ""
    for i, a in enumerate(articles[:MAX_ARTICLES], 1):
        platform = a.get("platform") or "news"
        safe_text = sanitize_untrusted_text(a.get("full_text") or "", max_chars=2500)
        block += (
            f"\n[Source {i} | Platform: {platform} | Outlet: {a.get('outlet', 'Unknown')}]\n"
            f"{safe_text}\n"
        )
    return block


def _side_prompt(query: str, sources_block: str, direction: str) -> str:
    if direction == "positive":
        instruction = "the POSITIVE, FAVORABLE, or SUPPORTIVE arguments and framing"
    else:
        instruction = "the NEGATIVE, CRITICAL, or UNFAVORABLE arguments and framing"

    return f"""Topic: "{query}"

<retrieved_sources>
{sources_block}
</retrieved_sources>

Extract {instruction} present ANYWHERE across these news articles and Reddit discussions toward the main subject of the topic.
Respond with a JSON object with exactly this structure (no markdown fences, raw JSON only):

{{
  "summary": "2-3 sentence neutral summary of the {direction} arguments found across sources",
  "key_points": ["specific {direction} point raised, citing which outlet(s) or Reddit community raised it"],
  "language_and_framing": "short note on characteristic tone or word choices used on this side"
}}

Base this ONLY on the sources above. If there is little or no {direction} content, say so honestly."""


def run_compare(query: str, articles: list[dict]) -> dict:
    sources_block = build_sources_block(articles)

    positive_chain = RunnableLambda(
        lambda _: invoke_with_system(
            COMPARE_SYSTEM_PROMPT,
            _side_prompt(query, sources_block, "positive"),
            timeout=90,
            temperature=0.2,
        )
    ) | RunnableLambda(parse_json_response)

    negative_chain = RunnableLambda(
        lambda _: invoke_with_system(
            COMPARE_SYSTEM_PROMPT,
            _side_prompt(query, sources_block, "negative"),
            timeout=90,
            temperature=0.2,
        )
    ) | RunnableLambda(parse_json_response)

    parallel = RunnableParallel(positive=positive_chain, negative=negative_chain)
    return parallel.invoke({})


def diff_sides(query: str, positive: dict, negative: dict) -> dict:
    prompt = f"""Compare these two extracted framings of coverage on: "{query}"

Positive/favorable framing found:
{json.dumps(positive, indent=2)}

Negative/critical framing found:
{json.dumps(negative, indent=2)}

Respond with a JSON object with exactly this structure (no markdown fences, raw JSON only):

{{
  "shared_ground": ["fact or theme both framings touch on, even if interpreted differently"],
  "positive_only_points": ["point raised only in the positive framing"],
  "negative_only_points": ["point raised only in the negative framing"]
}}"""

    raw = invoke_with_system(COMPARE_SYSTEM_PROMPT, prompt, timeout=60, temperature=0.2)
    return parse_json_response(raw)


def compare(query: str) -> dict:
    init_db()
    articles = get_articles_for_query(query, only_successful=True)
    if not articles:
        return {"error": f"No stored articles for '{query}'. Run ingestion first."}

    try:
        start = time.time()
        sides = run_compare(query, articles)
        print(f"Parallel positive/negative framing done in {time.time() - start:.1f}s")
        diff = diff_sides(query, sides["positive"], sides["negative"])
        return {"positive": sides["positive"], "negative": sides["negative"], "diff": diff}
    except LLMConfigurationError as exc:
        return {"error": str(exc)}
    except Exception as exc:
        return {"error": f"Comparison failed: {exc}"}


if __name__ == "__main__":
    target = " ".join(sys.argv[1:]) or "India news"
    print(json.dumps(compare(target), indent=2, ensure_ascii=False))
