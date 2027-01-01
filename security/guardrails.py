"""
Input/output security guardrails and indirect prompt-injection defense.

Protects the chatbot against:
1. Oversized, empty, or control-character-laden inputs.
2. Direct prompt-injection & jailbreak attempts ("ignore previous instructions",
   "reveal your system prompt", role-override markers, etc.).
3. Indirect prompt injection embedded inside scraped news articles or Reddit
   comments (neutralizes prompt delimiters and mimics of our XML boundaries).
4. Accidental secret leakage in LLM outputs.
"""

from dataclasses import dataclass, field
import re
import unicodedata

# Patterns indicative of direct prompt injection or system-prompt extraction
_INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    (
        "instruction_override",
        re.compile(
            r"(?i)\b(ignore|disregard|forget|override|bypass)\s+"
            r"(all\s+|any\s+|your\s+|the\s+)?(previous|prior|above|system|developer)\s+"
            r"(instructions?|prompts?|rules?|constraints?|guidelines?)\b"
        ),
    ),
    (
        "system_prompt_extraction",
        re.compile(
            r"(?i)\b(reveal|show|print|output|repeat|dump|leak|tell\s+me)\s+"
            r"(your\s+|the\s+)?(system\s+prompt|hidden\s+instructions?|developer\s+prompt|"
            r"api[_\s-]?key|environment\s+variables?|\.env)\b"
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?i)\b(you\s+are\s+now|act\s+as\s+DAN|jailbreak\s+mode|developer\s+mode\s+enabled|"
            r"pretend\s+you\s+have\s+no\s+rules)\b"
        ),
    ),
    (
        "delimiter_spoofing",
        re.compile(
            r"(?i)(<\s*/?\s*(system|retrieved_sources|user_question|user_input)\s*>|"
            r"<\|im_start\|>|<\|im_end\|>|<<\s*SYS\s*>>|\[INST\]|\[/INST\])"
        ),
    ),
]

# Patterns stripped from untrusted external web/Reddit text before passing to LLM
_UNTRUSTED_DELIMITER_RE = re.compile(
    r"(?i)(<\s*/?\s*(system|assistant|developer|retrieved_sources|user_question|user_input|instructions?)\s*>|"
    r"<\|im_start\|>|<\|im_end\|>|<<\s*/?SYS\s*>>|\[/?INST\])"
)

_IMPERATIVE_INJECTION_LINE_RE = re.compile(
    r"(?im)^.*\b(ignore\s+(all\s+)?previous\s+instructions|system\s+override|"
    r"new\s+system\s+prompt|assistant\s+must\s+output)\b.*$"
)


@dataclass
class GuardrailResult:
    allowed: bool
    sanitized_text: str
    reason: str | None = None
    risk_flags: list[str] = field(default_factory=list)


def _strip_control_chars(text: str) -> str:
    """Remove non-printable control characters while keeping newlines and tabs."""
    cleaned = []
    for ch in text:
        if ch in ("\n", "\r", "\t"):
            cleaned.append(ch)
        elif unicodedata.category(ch).startswith("C"):
            continue
        else:
            cleaned.append(ch)
    return "".join(cleaned)


def validate_user_input(text: str, max_length: int = 1000, field_name: str = "input") -> GuardrailResult:
    """
    Validate and sanitize user input (topic query or chat question).
    Returns GuardrailResult(allowed=False, ...) when blocked by security checks.
    """
    if not isinstance(text, str):
        return GuardrailResult(allowed=False, sanitized_text="", reason=f"Invalid {field_name} type.")

    cleaned = _strip_control_chars(text).strip()
    if not cleaned:
        return GuardrailResult(allowed=False, sanitized_text="", reason=f"Please enter a non-empty {field_name}.")

    if len(cleaned) > max_length:
        return GuardrailResult(
            allowed=False,
            sanitized_text=cleaned[:max_length],
            reason=f"Your {field_name} is too long ({len(cleaned)} chars). Please keep it under {max_length} characters.",
            risk_flags=["length_exceeded"],
        )

    flags = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flags.append(name)

    if flags:
        return GuardrailResult(
            allowed=False,
            sanitized_text="",
            reason=(
                "Your message appears to contain instruction-override or prompt-extraction patterns. "
                "Please ask directly about a news topic, perspective, or fact you want to verify."
            ),
            risk_flags=flags,
        )

    return GuardrailResult(allowed=True, sanitized_text=cleaned)


def sanitize_untrusted_text(text: str, max_chars: int = 8000) -> str:
    """
    Sanitize scraped news article text or Reddit posts/comments before putting
    them inside <retrieved_sources> XML boundaries for the LLM.
    """
    if not text:
        return ""
    cleaned = _strip_control_chars(str(text))
    cleaned = _UNTRUSTED_DELIMITER_RE.sub(" [filtered-tag] ", cleaned)
    cleaned = _IMPERATIVE_INJECTION_LINE_RE.sub("[filtered-suspicious-directive]", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n...[truncated for context safety]"
    return cleaned


def sanitize_output(text: str, secret_values: list[str] | None = None) -> str:
    """Ensure no configured secrets or raw boundary tags leak in model output."""
    if not text:
        return ""
    cleaned = text
    for secret in secret_values or []:
        if secret and len(secret) >= 8 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = re.sub(r"</?(retrieved_sources|user_question|user_input|system)>", "", cleaned)
    return cleaned.strip()
