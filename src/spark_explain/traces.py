"""All exceptions in a log, Java and Python, joined into cause chains."""

from __future__ import annotations

from . import errorclass, javatrace, pytrace
from .ingest import Line
from .model import ExceptionRecord


def find_exceptions(lines: list[Line]) -> list[ExceptionRecord]:
    """Top-level exceptions in log order; follow ``.cause`` for the rest of each chain."""
    java = javatrace.parse(lines)
    python = pytrace.parse(lines)
    pytrace.unwrap_python_exceptions(java)
    pytrace.unwrap_python_exceptions(python)
    records = pytrace.link(python, java)
    errorclass.annotate(records)
    return records
