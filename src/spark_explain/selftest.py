"""Check that catalog entries explain their own example logs.

An entry's ``example`` is a short log excerpt showing the failure it
describes. Running the normal analysis on it must pick a root cause that
this entry explains, ahead of every other entry; otherwise the match rules
are too loose, too strict, or overlap another entry.
"""

from __future__ import annotations

from dataclasses import dataclass

from .analysis import analyze
from .catalog import Catalog, Entry
from .ingest import parse_lines
from .matcher import explain

OK = "ok"
FAILED = "fail"
SKIPPED = "skip"


@dataclass
class CheckResult:
    entry: Entry
    outcome: str
    problem: str = ""


def check_entry(entry: Entry, catalog: Catalog) -> CheckResult:
    if not entry.example:
        return CheckResult(entry, SKIPPED, "no example")
    analysis = analyze([parse_lines(f"{entry.id} example", entry.example.splitlines())])
    root = analysis.root_cause
    if root is None:
        return CheckResult(entry, FAILED, "no failure found in the example")
    best = explain(analysis, catalog, limit=1)[0].best
    if best is None:
        return CheckResult(entry, FAILED, f"root cause {root.title!r} matched no entry")
    if best.entry.id != entry.id:
        return CheckResult(entry, FAILED, f"example is explained by {best.entry.id} instead")
    rendered = " ".join([best.explanation, *best.causes, *best.fixes])
    unfilled = sorted(n for n in entry.placeholders if f"<{n}>" in rendered)
    if unfilled:
        return CheckResult(entry, FAILED, "example does not provide " + ", ".join(unfilled))
    return CheckResult(entry, OK)


def check_catalog(catalog: Catalog, only: set[str] | None = None) -> list[CheckResult]:
    """Check every entry (or only the ids in ``only``) against the whole catalog."""
    return [check_entry(e, catalog) for e in catalog if only is None or e.id in only]
