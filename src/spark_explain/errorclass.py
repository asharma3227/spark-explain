"""Spark error classes and SQLSTATE codes.

Since Spark 3.4 most user-facing errors start with an error class in
brackets and, from 3.5, end with the SQLSTATE::

    [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column ... cannot be resolved. ... SQLSTATE: 42703

The error class is the most precise thing in a Spark log to match on, so
every record in a chain gets both fields filled in when its message has them.
"""

from __future__ import annotations

import re
from typing import Iterable

from .model import ExceptionRecord

# An underscore or dot is required so "[ERROR] ..." or "[main] ..." never count.
_ERROR_CLASS = re.compile(r"^\s*\[(?P<cls>[A-Z_][A-Z0-9_]*(?:\.[A-Z_][A-Z0-9_]*)*)\]")
_SQLSTATE = re.compile(r"\bSQLSTATE:?\s*(?P<state>[0-9A-Z]{5})\b")


def extract(message: str) -> tuple[str | None, str | None]:
    """Return ``(error_class, sqlstate)`` found in an exception message."""
    cls = None
    m = _ERROR_CLASS.match(message)
    if m and ("_" in m.group("cls") or "." in m.group("cls")):
        cls = m.group("cls")
    s = _SQLSTATE.search(message)
    return cls, (s.group("state") if s else None)


def annotate(records: Iterable[ExceptionRecord]) -> None:
    """Fill ``error_class`` and ``sqlstate`` on every record reachable from ``records``."""
    for top in records:
        for node in top.walk():
            node.error_class, node.sqlstate = extract(node.message)


def parent_class(error_class: str) -> str:
    """``UNRESOLVED_COLUMN.WITH_SUGGESTION`` -> ``UNRESOLVED_COLUMN``."""
    return error_class.split(".", 1)[0]
