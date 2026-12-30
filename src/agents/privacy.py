"""Best-effort masking for incident text, tool evidence and stored records."""

import os
import re
from pathlib import Path

MASK = "[REDACTED]"
ROOT = Path(__file__).resolve().parents[2]
FIELD = (
    r"(?:(?:[a-z0-9]{1,32}[_-]){0,3}(?:password|passwd|secret|api[_ -]?key|"
    r"(?:access[_-]?|refresh[_-]?|auth[_-]?)?token|authorization|cookie|"
    r"private[_-]?key|ssn|card[_ -]?number|cvv|session[_-]?id|phone|email))"
)
SENSITIVE = re.compile(FIELD, re.I)
ASSIGNMENT = re.compile(
    r"""(?i)\b(""" + FIELD +
    r""")\b["']?\s*[:=]\s*(?:(?:bearer|basic)\s+)?(?:"[^"\n]*"|'[^'\n]*'|[^\s,;&}]+)"""
)
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
PATTERNS = [
    re.compile(r"(?i)\b(?:bearer|basic)\s+[a-z0-9._~+/=-]+"),
    re.compile(r"\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza)[\w-]{10,}"),
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"),
    re.compile(r"\b\w+://[^\s/]+@"),
    re.compile(r"(?i)[\w.+-]{1,64}@[\w.-]+\.[a-z]{2,}"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"),
    re.compile(r"(?<!\w)(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b"),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    re.compile(r"""(?:/(?:Users|home|private|var|tmp|etc)/|[A-Za-z]:\\)[^\s"']+"""),
]


def redact(text: str) -> str:
    text = text.replace(str(ROOT) + "/", "")
    for name in ("OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        value = os.getenv(name)
        if value:
            text = text.replace(value, MASK)
    text = PRIVATE_KEY.sub(MASK, text)
    for pattern in PATTERNS:
        text = pattern.sub(MASK, text)
    return ASSIGNMENT.sub(lambda match: f"{match[1]}={MASK}", text)


def sanitize(value):
    if isinstance(value, dict):
        return {redact(k): MASK if SENSITIVE.fullmatch(k) else sanitize(v)
                for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    return redact(value) if isinstance(value, str) else value
