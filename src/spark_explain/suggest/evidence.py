"""Check that a suggestion's evidence really is in the log.

Providers are asked to quote the lines that support their answer. A quote
that does not appear in the excerpt means the answer is not grounded in this
log; such quotes are dropped, and an answer with no supported evidence is
shown with low confidence and a warning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..excerpt import Excerpt
from .schema import Suggestion

MIN_QUOTE = 8  # shorter quotes ("Error", "OOM") match anything and prove nothing

_PREFIX = re.compile(r"^\s*(?:[\w.<>-]+:\d+\|\s?|L?\d+:\s)")  # "driver.log:12| " or "L12: "
_EDGES = re.compile(r"^[\s\"'`]+|[\s\"'`]+$|^\.\.\.|\.\.\.$")


def _normalize(text: str) -> str:
    text = _PREFIX.sub("", text)
    for _ in range(2):
        text = _EDGES.sub("", text)
    return " ".join(text.split())


@dataclass
class Checked:
    suggestion: Suggestion
    supported: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    @property
    def grounded(self) -> bool:
        return bool(self.supported)

    @property
    def confidence(self) -> str:
        """The provider's confidence, or "low" when none of its evidence is in the log."""
        return self.suggestion.confidence if self.grounded else "low"


def check_evidence(suggestion: Suggestion, excerpt: Excerpt) -> Checked:
    lines = [_normalize(line.text) for line in excerpt.lines]
    joined = " ".join(lines)
    checked = Checked(suggestion)
    for quote in suggestion.evidence:
        needle = _normalize(quote)
        if len(needle) >= MIN_QUOTE and (any(needle in line for line in lines) or needle in joined):
            checked.supported.append(quote)
        else:
            checked.unsupported.append(quote)
    return checked
