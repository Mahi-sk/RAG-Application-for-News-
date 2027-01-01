"""
Step 6: Grounded conversational Q&A over indexed News + Reddit sources.

Features:
- Input security guardrails (prompt injection & length checks)
- Conversation-aware query rewriting for accurate follow-up retrieval
- Strict System Prompt + XML-isolated untrusted context
- Structured citations returned alongside every answer
"""

import sys
from config.settings import settings
from prompts.system_prompts import CHAT_QA_SYSTEM_PROMPT
from rag.llm_client import LLMConfigurationError, invoke_with_system
from rag.vector_store import retrieve_balanced
from security.guardrails import sanitize_untrusted_text, validate_user_input


def _contextualize_retrieval_query(question: str, original_query: str, history: list[dict]) -> str:
    """
    Combine the active news topic and recent user question so short follow-ups
    (e.g. 'what was the government stand on it?') retrieve the right passages.
    """
    recent_user_turns = []
    for turn in history[-2:]:
        if turn.get("role") == "user" and turn.get("content"):
            recent_user_turns.append(turn["content"])
        elif turn.get("question"):
            recent_user_turns.append(turn["question"])

    if recent_user_turns:
        return f"{original_query} | {' '.join(recent_user_turns[-1:])} | {question}"
    return f"{original_query} | {question}"


def retrieve_for_question(
    question: str,
    original_query: str,
    history: list[dict] | None = None,
    top_k: int | None = None,
) -> list[dict]:
    search_query = _contextualize_retrieval_query(question, original_query, history or [])
    max_total = top_k or settings.chunks_per_answer
    return retrieve_balanced(
        query_text=search_query,
        original_query=original_query,
        max_chunks_per_outlet=2,
        total_candidates=40,
        max_total=max_total,
    )


def build_chat_prompt(question: str, original_query: str, chunks: list[dict]) -> str:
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

    return f"""Active News Topic: "{original_query}"

<retrieved_sources>
{sources_block}
</retrieved_sources>

<user_question>
{question}
</user_question>

Answer neutrally and concisely using ONLY the retrieved sources above, citing outlet or Reddit community names inline."""


def _extract_citations(chunks: list[dict]) -> list[dict]:
    seen_urls: set[str] = set()
    citations: list[dict] = []
    for c in chunks:
        m = c["metadata"]
        url = m.get("url") or ""
        outlet = m.get("outlet") or "Unknown"
        dedup_key = f"{outlet}::{url}"
        if dedup_key in seen_urls:
            continue
        seen_urls.add(dedup_key)
        citations.append({
            "outlet": outlet,
            "platform": m.get("platform", "news"),
            "govt_stance": m.get("govt_stance", "unknown"),
            "editorial_lean": m.get("editorial_lean", "unknown"),
            "title": m.get("title", ""),
            "url": url,
            "snippet": (c.get("text") or "")[:220],
        })
    return citations


def chat_with_citations(question: str, original_query: str, history: list[dict] | None = None) -> dict:
    """
    Execute one secure, grounded conversational turn and return:
    {"answer": str, "citations": list[dict], "blocked": bool}
    """
    guard = validate_user_input(
        question,
        max_length=settings.max_chat_message_length,
        field_name="question",
    )
    if not guard.allowed:
        return {
            "answer": guard.reason or "Your question could not be processed.",
            "citations": [],
            "blocked": True,
            "risk_flags": guard.risk_flags,
        }

    safe_question = guard.sanitized_text
    history_slice = (history or [])[-settings.max_history_turns :]
    chunks = retrieve_for_question(safe_question, original_query, history=history_slice)

    if not chunks:
        return {
            "answer": (
                "I don't have any indexed articles or Reddit discussions for this topic yet. "
                "Try searching the topic first."
            ),
            "citations": [],
            "blocked": False,
        }

    user_prompt = build_chat_prompt(safe_question, original_query, chunks)
    try:
        answer = invoke_with_system(
            CHAT_QA_SYSTEM_PROMPT,
            user_prompt,
            history=history_slice,
            timeout=60,
            temperature=0.2,
        )
    except LLMConfigurationError as exc:
        return {"answer": str(exc), "citations": [], "blocked": False}
    except Exception as exc:
        return {
            "answer": f"I encountered an error generating a response: {exc}",
            "citations": [],
            "blocked": False,
        }

    return {
        "answer": answer,
        "citations": _extract_citations(chunks),
        "blocked": False,
    }


def chat_once(question: str, original_query: str, history: list[dict]) -> str:
    """Backwards-compatible helper returning only the assistant answer string."""
    return chat_with_citations(question, original_query, history)["answer"]


if __name__ == "__main__":
    topic = " ".join(sys.argv[1:]) or "India news"
    print(f"Chatting about: '{topic}' (type 'exit' to quit)\n")
    turns: list[dict] = []
    while True:
        q = input("You: ").strip()
        if q.lower() in ("exit", "quit"):
            break
        if not q:
            continue
        res = chat_with_citations(q, topic, turns)
        print(f"\nAssistant: {res['answer']}\n")
        if not res["blocked"]:
            turns.append({"question": q, "answer": res["answer"]})
