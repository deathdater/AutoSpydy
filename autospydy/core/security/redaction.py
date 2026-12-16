"""Secret redaction for logs, API evidence, event journals, and agent memory."""

from __future__ import annotations

import logging
import re
from typing import Any

MASK = "***REDACTED***"

SENSITIVE_KEYS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "x-api-key",
    "cookie",
    "set-cookie",
    "bearer",
    "private_key",
    "client_secret",
    "credit_card",
    "cvv",
    "ssn",
)

_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*)([^\s,;\"']+)"),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
]


def is_sensitive_key(key: str | None) -> bool:
    if not key:
        return False
    lower = key.strip().lower()
    return any(tok in lower for tok in SENSITIVE_KEYS)


def redact_text(text: str) -> str:
    if not text:
        return text
    out = _PATTERNS[0].sub(rf"\1{MASK}", text)
    out = _PATTERNS[1].sub(rf"\1{MASK}", out)
    out = _PATTERNS[2].sub(MASK, out)
    return out


def sanitize_mapping(data: Any, max_str_len: int = 2000) -> Any:
    """Recursively redact sensitive keys/patterns and truncate oversized strings."""
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for k, v in data.items():
            key_s = str(k)
            if is_sensitive_key(key_s):
                result[key_s] = MASK if v not in (None, "") else v
            else:
                result[key_s] = sanitize_mapping(v, max_str_len=max_str_len)
        return result
    if isinstance(data, list):
        return [sanitize_mapping(item, max_str_len=max_str_len) for item in data[:200]]
    if isinstance(data, str):
        cleaned = redact_text(data)
        if len(cleaned) > max_str_len:
            return cleaned[:max_str_len] + "...[truncated]"
        return cleaned
    return data


class RedactingLogFilter(logging.Filter):
    """Scrubs secrets from Python log records before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        return True
