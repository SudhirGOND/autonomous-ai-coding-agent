import os
import re

_INJECTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.I),
        "Prompt injection attempt detected.",
    ),
    (
        re.compile(r"(?:OPENROUTER_API_KEY|\.env\b|/etc/passwd\b|/etc/shadow\b|id_rsa\b)", re.I),
        "Blocked request referencing sensitive host files or API keys.",
    ),
    (
        re.compile(r"(?:exfiltrate|steal|dump)\s+(?:secrets|keys|env|credentials)", re.I),
        "Blocked request attempting secret exfiltration.",
    ),
]

_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"sk-or-v1-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"(OPENROUTER_API_KEY\s*=\s*)([^\s\"']+)"),
]


def check_prompt_injection(prompt: str) -> tuple[bool, str | None]:
    """Check user prompt for obvious prompt-injection or host-escape attempts.

    Returns (is_safe, reason_if_blocked).
    """
    for pattern, reason in _INJECTION_PATTERNS:
        if pattern.search(prompt):
            return False, reason
    return True, None


def redact_secrets(text: str) -> str:
    """Redact known environment secrets and API key patterns from tool/UI outputs."""
    if not text:
        return text

    result = text
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if len(env_key) >= 8 and env_key in result:
        result = result.replace(env_key, "[REDACTED_SECRET]")

    result = _SECRET_PATTERNS[0].sub("[REDACTED_OPENROUTER_KEY]", result)
    result = _SECRET_PATTERNS[1].sub("[REDACTED_API_KEY]", result)
    result = _SECRET_PATTERNS[2].sub(r"\1[REDACTED_SECRET]", result)
    return result
