"""
Step 7 (simplified): compare mode using LangChain's RunnableParallel to
extract the positive/favorable and negative/critical arguments present
across ALL retrieved articles at once -- run concurrently, not sequentially.

This replaces the earlier per-article stance-tagging approach. That
approach forced a single label onto each whole article, which breaks
down when one article contains BOTH positive and negative angles (very
common in real reporting). Extracting arguments directly from the full
set of articles is more accurate and needs no separate tagging step.

Works for ANY topic -- political, economic, corporate -- since it's
just "what are the positive arguments/framing here" vs "what are the
negative arguments/framing here", not tied to any fixed category system.

Run directly:
    python -m rag.compare_chain "India farm bill protests 2020"
    python -m rag.compare_chain "Company X quarterly earnings"
"""

import os
import sys
import json
import time
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.runnables import RunnableParallel, RunnableLambda
from storage.db import get_articles_for_query, init_db

load_dotenv()

MODEL_NAME = "gemini-3.6-flash"
MAX_ARTICLES = 15  # plenty given Gemini's context window; no chunking/vector store needed


def get_llm():
    return ChatGoogleGenerativeAI(model=MODEL_NAME, google_api_key=os.getenv("GOOGLE_API_KEY"), timeout=90)


def _extract_text(response) -> str:
    if isinstance(response.content, str):
        return response.content
    parts = []
    for block in response.content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)


def _parse_json(raw_text: str) -> dict:
    raw_text = raw_text.strip()
    if raw_text.startswith("```"):
        raw_text = raw_text.strip("`")
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return {"error": "Could not parse LLM response as JSON", "raw_response": raw_text}


def build_sources_block(articles: list[dict]) -> str:
    block = ""
    for i, a in enumerate(articles[:MAX_ARTICLES], 1):
        block += f"\n[Source {i} - {a['outlet']}]\n{a['full_text']}\n"
    return block


def _side_prompt(query: str, sources_block: str, direction: str) -> str:
    if direction == "positive":
        instruction = "the POSITIVE, FAVORABLE, or SUPPORTIVE arguments and framing"
    else:
        instruction = "the NEGATIVE, CRITICAL, or UNFAVORABLE arguments and framing"

    return f"""Below are full articles covering: "{query}"

{sources_block}

Extract {instruction} present ANYWHERE across these articles, toward the
main subject of the topic. A single article may contain both positive and
negative angles -- pull out only the {direction} ones, regardless of which
outlet said it.

Respond with a JSON object with exactly this structure (no markdown fences, raw JSON only):

{{
  "summary": "2-3 sentence summary of the {direction} case as covered in these articles",
  "key_points": ["specific {direction} point raised, with which outlet(s) raised it", "..."],
  "language_and_framing": "short note on characteristic tone/word choices for this side"
}}

Base this ONLY on the articles above. If there is little or no {direction} content, say so honestly rather than inventing points."""


def run_compare(query: str, articles: list[dict]) -> dict:
    sources_block = build_sources_block(articles)
    llm = get_llm()

    positive_chain = RunnableLambda(lambda _: llm.invoke(_side_prompt(query, sources_block, "positive"))) | RunnableLambda(_extract_text) | RunnableLambda(_parse_json)
    negative_chain = RunnableLambda(lambda _: llm.invoke(_side_prompt(query, sources_block, "negative"))) | RunnableLambda(_extract_text) | RunnableLambda(_parse_json)

    # Runs both prompts CONCURRENTLY, not one after another -- this is
    # LangChain's parallel execution, cutting wall-clock time roughly in
    # half compared to calling them sequentially.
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
  "shared_ground": ["fact or theme both framings seem to touch on, even if interpreted differently", "..."],
  "positive_only_points": ["point raised only in the positive framing", "..."],
  "negative_only_points": ["point raised only in the negative framing", "..."]
}}"""

    llm = get_llm()
    response = llm.invoke(prompt)
    return _parse_json(_extract_text(response))


def compare(query: str) -> dict:
    init_db()
    articles = get_articles_for_query(query, only_successful=True)

    if not articles:
        return {"error": f"No stored articles for '{query}'. Run pipeline.py first."}

    print(f"Running positive and negative extraction in parallel across {min(len(articles), MAX_ARTICLES)} articles...")
    start = time.time()
    sides = run_compare(query, articles)
    print(f"  both done in {time.time() - start:.1f}s (concurrently)")

    print("Diffing the two sides...")
    start = time.time()
    diff = diff_sides(query, sides["positive"], sides["negative"])
    print(f"  done in {time.time() - start:.1f}s")

    return {"positive": sides["positive"], "negative": sides["negative"], "diff": diff}


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"
    result = compare(query)
    print("\n" + json.dumps(result, indent=2, ensure_ascii=False))