"""
Natural-language query understanding & intent router for News Lens.

Lets the user type whatever vague memory or question they have about a news
story (e.g., "hey i heard something about farmers protesting near delhi in 2020")
and turns it into a clean, neutral search query for news outlets and Reddit.
"""

import re
from prompts.system_prompts import QUERY_ANALYZER_SYSTEM_PROMPT
from rag.llm_client import LLMConfigurationError, invoke_with_system, is_llm_configured, parse_json_response
from security.guardrails import validate_user_input

_GREETING_RE = re.compile(
    r"^(hi+|hello+|hey+|hii+|namaste|good\s*(morning|afternoon|evening)|help|what\s+can\s+you\s+do|who\s+are\s+you)[\s!?.]*$",
    re.IGNORECASE,
)

_FILLER_PREFIXES = (
    r"^(hey|hi|hello|please|can you|could you|tell me|i want to know|i heard|"
    r"something about|what happened (with|to|in)|news about|search for|find news on)\s+"
)


def _heuristic_extract_query(user_input: str) -> dict:
    """Deterministic fallback query extraction when LLM is unavailable."""
    cleaned = user_input.strip()
    for _ in range(3):
        updated = re.sub(_FILLER_PREFIXES, "", cleaned, flags=re.IGNORECASE).strip()
        if updated == cleaned:
            break
        cleaned = updated

    cleaned = re.sub(r"[?!.]+$", "", cleaned).strip()
    words = cleaned.split()
    search_query = " ".join(words[:10]) if words else user_input.strip()[:80]
    topic_title = search_query.title() if len(search_query) <= 60 else f"{search_query[:57]}..."
    return {
        "intent": "news_search",
        "search_query": search_query,
        "topic_title": topic_title,
        "key_angles": [
            "What are the verified facts agreed upon across sources?",
            "What was the government or official stand?",
            "What did critics, opposition, and Reddit communities say?",
        ],
    }


def analyze_user_input(user_input: str, has_active_topic: bool = False, active_topic_title: str = "") -> dict:
    """
    Validate input through security guardrails, detect intent, and extract
    a clean neutral search query + topic title.
    """
    guard = validate_user_input(user_input, max_length=500, field_name="message")
    if not guard.allowed:
        return {
            "blocked": True,
            "reason": guard.reason,
            "risk_flags": guard.risk_flags,
            "intent": "blocked",
        }

    text = guard.sanitized_text
    if _GREETING_RE.match(text):
        return {
            "blocked": False,
            "intent": "greeting_or_help",
            "search_query": "",
            "topic_title": "",
            "key_angles": [],
        }

    if not is_llm_configured():
        result = _heuristic_extract_query(text)
        result["blocked"] = False
        return result

    context_line = (
        f"Active topic currently open in chat: \"{active_topic_title}\""
        if has_active_topic
        else "No active topic is currently open."
    )
    prompt = (
        f"{context_line}\n\n"
        f"<user_input>\n{text}\n</user_input>"
    )

    try:
        raw = invoke_with_system(QUERY_ANALYZER_SYSTEM_PROMPT, prompt, timeout=30, temperature=0.1)
        parsed = parse_json_response(raw)
        if "error" in parsed or not parsed.get("intent"):
            fallback = _heuristic_extract_query(text)
            fallback["blocked"] = False
            return fallback

        intent = parsed.get("intent", "news_search")
        if intent not in ("news_search", "follow_up", "greeting_or_help", "off_topic"):
            intent = "news_search"
        if intent == "follow_up" and not has_active_topic:
            intent = "news_search"

        fallback = _heuristic_extract_query(text)
        return {
            "blocked": False,
            "intent": intent,
            "search_query": (parsed.get("search_query") or fallback["search_query"]).strip(),
            "topic_title": (parsed.get("topic_title") or fallback["topic_title"]).strip(),
            "key_angles": parsed.get("key_angles") or fallback["key_angles"],
        }
    except LLMConfigurationError:
        fallback = _heuristic_extract_query(text)
        fallback["blocked"] = False
        return fallback
    except Exception:
        fallback = _heuristic_extract_query(text)
        fallback["blocked"] = False
        return fallback
