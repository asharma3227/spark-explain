"""Remove secrets and personal data from log text before it leaves the machine.

Spark logs routinely contain credentials in configuration dumps and JDBC
URLs, internal hostnames and IP addresses, user names in paths and email
addresses. Redaction replaces them with typed markers (``<ip>``,
``<email>``, ``<redacted>``) so the text still reads naturally and the
structure of the error is kept. Teams can add their own patterns.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

_SECRET_WORDS = r"password|passwd|pwd|secret|token|api[_.-]?key|access[_.-]?key|private[_.-]?key|credentials?|session[_.-]?key"

# (name, pattern, replacement). Order matters: secrets first, then URLs with
# credentials, then addresses and identifiers.
_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "private_key",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
        "<private-key>",
    ),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA)[0-9A-Z]{16}\b"), "<aws-key-id>"),
    ("jwt", re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"), "<jwt>"),
    ("bearer", re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{12,}"), r"\1 <redacted>"),
    (
        "secret_setting",
        re.compile(
            r"(?i)(\b[\w.-]*(?:" + _SECRET_WORDS + r")[\w.-]*[\"']?\s*(?:=|:|->)\s*)"
            r"(?!<[\w-]+>)"  # already replaced by an earlier rule
            r"(\"[^\"]*\"|'[^']*'|[^\s,;&)\]}\"']+)"
        ),
        r"\1<redacted>",
    ),
    ("url_credentials", re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1<user>:<redacted>@"),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"), "<email>"),
    ("aws_host", re.compile(r"\bip-\d{1,3}-\d{1,3}-\d{1,3}-\d{1,3}(?:\.[\w-]+)*"), "<host>"),
    (
        "ipv4",
        re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])"),
        "<ip>",
    ),
    ("home", re.compile(r"(/(?:home|Users)/)[^/\s]+"), r"\1<user>"),
    ("aws_account", re.compile(r"\barn:aws[\w-]*:[\w-]+:[\w-]*:\d{12}:"), "arn:aws:<service>:<region>:<account>:"),
]

RULE_NAMES = tuple(name for name, _, _ in _RULES)


@dataclass
class Redacted:
    text: str
    counts: Counter[str] = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


class Redactor:
    """Applies the built-in rules plus any extra patterns, counting what it replaced."""

    def __init__(self, extra_patterns: Iterable[str] = ()):
        self.rules = list(_RULES)
        for n, pattern in enumerate(extra_patterns, 1):
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"redaction pattern {pattern!r} is not a valid regex: {exc}") from None
            self.rules.append((f"custom_{n}", compiled, "<redacted>"))

    def redact(self, text: str) -> Redacted:
        counts: Counter[str] = Counter()
        for name, pattern, replacement in self.rules:
            text, n = pattern.subn(replacement, text)
            if n:
                counts[name] += n
        return Redacted(text, counts)


def redact(text: str, extra_patterns: Iterable[str] = ()) -> Redacted:
    return Redactor(extra_patterns).redact(text)
