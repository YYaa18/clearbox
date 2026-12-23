"""Secret redaction utilities for traces, logs, exceptions, and exports (DOD-04 / NFR-08)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "x_api_key",
    "authorization",
    "bearer",
    "secret",
    "password",
    "passwd",
    "access_token",
    "auth_token",
    "refresh_token",
    "token",
    "private_key",
    "credential",
)

SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bcb_test_secret_[A-Za-z0-9_-]{4,}\b"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(
        r"(?i)(?:api[_-]?key|x-api-key|secret|password|token)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}['\"]?"
    ),
)


SAFE_NUMERIC_KEYS: frozenset[str] = frozenset(
    {
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "gen_ai.request.max_tokens",
        "input_tokens",
        "output_tokens",
        "max_tokens",
        "total_tokens",
    }
)


def _is_sensitive_key(key: str) -> bool:
    lower = key.lower().replace("-", "_")
    if lower in SAFE_NUMERIC_KEYS:
        return False
    return any(part in lower for part in SENSITIVE_KEY_PARTS)


def redact_text(text: str, *, extra_literals: Iterable[str] = ()) -> str:
    """Replace recognized secret patterns or explicit literal secrets in text."""
    result = text
    for literal in extra_literals:
        if literal and literal in result:
            result = result.replace(literal, "[REDACTED:secret]")
    for pattern in SECRET_VALUE_PATTERNS:
        result = pattern.sub("[REDACTED:secret]", result)
    return result


def redact_value(
    value: Any,
    *,
    key_name: str | None = None,
    extra_literals: Iterable[str] = (),
) -> Any:
    """Recursively redact sensitive keys and secret-shaped strings."""
    literals = tuple(extra_literals)
    if key_name is not None and _is_sensitive_key(key_name):
        if isinstance(value, str) and value.startswith("env:"):
            # Reference name like "env:OPENAI_API_KEY" is safe to keep.
            return value
        if isinstance(value, str) and value.startswith("secret:"):
            return value
        return f"[REDACTED:{key_name}]"
    if isinstance(value, str):
        return redact_text(value, extra_literals=literals)
    if isinstance(value, list):
        return [redact_value(item, extra_literals=literals) for item in value]
    if isinstance(value, dict):
        return {
            str(k): redact_value(v, key_name=str(k), extra_literals=literals)
            for k, v in value.items()
        }
    return value
