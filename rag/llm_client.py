"""
Shared Gemini LLM client, structured message invocation, and safe JSON parsing.
"""

import json
import re
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from config.settings import settings
from security.guardrails import sanitize_output


class LLMConfigurationError(RuntimeError):
    """Raised when GOOGLE_API_KEY is missing or unconfigured."""


def is_llm_configured() -> bool:
    key = settings.google_api_key
    return bool(key and key != "your_key_here" and len(key) > 10)


def get_llm(timeout: int | None = None, temperature: float | None = None) -> ChatGoogleGenerativeAI:
    if not is_llm_configured():
        raise LLMConfigurationError(
            "GOOGLE_API_KEY is not configured. Copy .env.example to .env and add a valid Gemini API key."
        )
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        timeout=timeout or settings.llm_timeout_seconds,
        temperature=settings.llm_temperature if temperature is None else temperature,
    )


def extract_text(response) -> str:
    """Handle both plain-string and structured-block response formats."""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return str(content)


def invoke_with_system(
    system_prompt: str,
    user_prompt: str,
    history: list[dict] | None = None,
    timeout: int | None = None,
    temperature: float | None = None,
) -> str:
    """
    Invoke the LLM with an explicit SystemMessage, optional conversation turns,
    and a final HumanMessage. Sanitizes output against accidental secret leaks.
    """
    llm = get_llm(timeout=timeout, temperature=temperature)
    messages = [SystemMessage(content=system_prompt)]

    for turn in history or []:
        role = turn.get("role")
        if role == "user" and turn.get("content"):
            messages.append(HumanMessage(content=turn["content"]))
        elif role == "assistant" and turn.get("content"):
            messages.append(AIMessage(content=turn["content"]))
        elif "question" in turn and "answer" in turn:
            messages.append(HumanMessage(content=turn["question"]))
            messages.append(AIMessage(content=turn["answer"]))

    messages.append(HumanMessage(content=user_prompt))
    response = llm.invoke(messages)
    raw = extract_text(response)
    return sanitize_output(raw, secret_values=[settings.google_api_key])


def parse_json_response(raw_text: str) -> dict:
    """Parse raw JSON from LLM output, stripping markdown code fences if present."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Attempt to extract first top-level JSON object
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                pass
        return {"error": "Could not parse LLM response as JSON", "raw_response": cleaned}
