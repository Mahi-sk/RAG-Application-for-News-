"""
Step 5: RAG synthesis - the actual "explain" feature.

Takes a query, retrieves balanced chunks across outlets from Chroma,
and prompts Gemini to produce a structured breakdown rather than a
single blended summary. This structure IS the "correct representation":
it separates what is agreed upon from what is disputed, instead of
quietly picking a side.
"""

import os
import sys
import json
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from rag.vector_store import get_collection, get_embedding_model

load_dotenv()

MODEL_NAME = "gemini-3.6-flash"
CHUNKS_PER_OUTLET = 3  # cap so no single outlet dominates the context


def get_llm():
    return ChatGoogleGenerativeAI(model=MODEL_NAME, google_api_key=os.getenv("GOOGLE_API_KEY"))


def _extract_text(response) -> str:
    """Handle both plain-string and structured-block response formats."""
    if isinstance(response.content, str):
        return response.content
    parts = []
    for block in response.content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)


def get_balanced_context(query: str, original_query: str) -> list[dict]:
    """
    Retrieve chunks grouped by outlet, capped per outlet, so the LLM's
    input is balanced across sources instead of dominated by whichever
    outlet happened to produce the most similar-sounding text.
    """
    model = get_embedding_model()
    collection = get_collection()

    query_embedding = model.encode([query]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=50,  # pull generously, then trim per outlet below
        where={"query": original_query},
    )

    by_outlet = {}
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        outlet = meta["outlet"]
        by_outlet.setdefault(outlet, [])
        if len(by_outlet[outlet]) < CHUNKS_PER_OUTLET:
            by_outlet[outlet].append({"text": doc, "metadata": meta})

    balanced = []
    for outlet_chunks in by_outlet.values():
        balanced.extend(outlet_chunks)
    return balanced


def build_prompt(query: str, chunks: list[dict]) -> str:
    sources_block = ""
    for i, c in enumerate(chunks, 1):
        m = c["metadata"]
        sources_block += f"\n[Source {i} - {m['outlet']} ({m['govt_stance']}/{m['editorial_lean']})]\n{c['text']}\n"

    return f"""You are analyzing news coverage of: "{query}"

Below are excerpts from {len(set(c['metadata']['outlet'] for c in chunks))} different outlets covering this topic.

{sources_block}

Based ONLY on the excerpts above, respond with a JSON object with exactly this structure (no markdown fences, just raw JSON):

{{
  "summary": "2-3 sentence neutral overview a student could read first",
  "agreed_facts": ["fact stated consistently across most/all sources", "..."],
  "disputed_or_partial_claims": ["claim made by only some sources, with which outlet(s) made it", "..."],
  "framing_differences": ["how the same fact is described differently across sources, if any", "..."],
  "glossary": {{"term": "simple definition for a student unfamiliar with it"}}
}}

Do not add facts not present in the excerpts. If sources disagree, reflect that honestly rather than picking a side."""


def explain(query: str) -> dict:
    chunks = get_balanced_context(query, original_query=query)
    if not chunks:
        return {"error": f"No indexed chunks found for '{query}'. Run the pipeline and vector_store indexing first."}

    prompt = build_prompt(query, chunks)
    llm = get_llm()
    response = llm.invoke(prompt)
    raw_text = _extract_text(response).strip()

    # Strip accidental markdown fences if the model adds them anyway
    if raw_text.startswith("```"):
        raw_text = raw_text.strip("`")
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]

    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return {"error": "Could not parse LLM response as JSON", "raw_response": raw_text}


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"
    result = explain(query)
    print(json.dumps(result, indent=2, ensure_ascii=False))
