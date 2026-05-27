"""Secret redaction helpers for untrusted evidence excerpts."""

from __future__ import annotations

import re


REDACTION_PATTERNS = [
    re.compile(r"(?i)(password|passwd|pwd)\s*=\s*([^\s,;]+)"),
    re.compile(r"(?i)(secret[_-]?key|aws_secret_access_key)\s*=\s*([^\s,;]+)"),
    re.compile(r"(?i)(token|api[_-]?key)\s*=\s*([^\s,;]+)"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)jdbc:postgresql://([^/@\s]+):([^/@\s]+)@"),
]


def redact(text: str) -> str:
    redacted = text
    for pattern in REDACTION_PATTERNS:
        if pattern.pattern.startswith("(?i)jdbc"):
            redacted = pattern.sub("jdbc:postgresql://[REDACTED]:[REDACTED]@", redacted)
        elif pattern.groups >= 2:
            redacted = pattern.sub(lambda match: f"{match.group(1)}=[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted
