"""Check that catalog entries explain their own example logs.

An entry's ``example`` is a short log excerpt showing the failure it
describes. Running the normal analysis on it must pick a root cause that
this entry explains, ahead of every other entry; otherwise the match rules
are too loose, too strict, or overlap another entry.

``strict`` adds checks on how the entry is written (``lint_entry``): the
things a reviewer would otherwise have to catch by eye.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .analysis import analyze
from .catalog import Catalog, Entry
from .ingest import parse_lines
from .matcher import explain
from .redact import Redactor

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


_LEFTOVER = re.compile(r"\b(?:TODO|FIXME|XXX|TBD)\b")
_TITLE_LIMIT = 72
# Rules for things that must never be in an example; addresses and host names
# are left out because examples use made-up ones.
_PRIVATE = {"private_key", "aws_key", "jwt", "bearer", "secret_setting", "url_credentials", "email", "aws_account"}
_PRIVATE_REDACTOR = Redactor()
_PRIVATE_REDACTOR.rules = [rule for rule in _PRIVATE_REDACTOR.rules if rule[0] in _PRIVATE]


def lint_entry(entry: Entry) -> list[str]:
    """Problems in how an entry is written, in the order a reviewer would raise them."""
    problems: list[str] = []
    texts = [entry.title, entry.explanation, *entry.causes, *entry.fixes]
    if any(_LEFTOVER.search(t) for t in texts):
        problems.append("TODO text left in the entry")
    if len(entry.title) > _TITLE_LIMIT:
        problems.append(f"title is longer than {_TITLE_LIMIT} characters")
    if entry.title.endswith("."):
        problems.append("title ends with a full stop")
    extracted = {name for p in entry.extract for name in p.groupindex}
    unused = sorted(extracted - entry.placeholders)
    if unused:
        problems.append("extracted but never used: " + ", ".join(unused))
    for items, what in ((entry.causes, "cause"), (entry.fixes, "fix")):
        if len(set(items)) != len(items):
            problems.append(f"a {what} is listed twice")
    if len(entry.fixes) < 2:
        problems.append("give at least two fixes, in the order to try them")
    insecure = [url for url in entry.docs if not url.startswith("https://")]
    if insecure:
        problems.append("docs links must be https: " + ", ".join(insecure))
    if not entry.docs:
        problems.append("no docs link backs the fixes")
    if not entry.example:
        problems.append("no example")
    else:
        private = _PRIVATE_REDACTOR.redact(entry.example).counts
        if private:
            problems.append("example may contain private data: " + ", ".join(sorted(private)))
    return problems


def check_catalog(catalog: Catalog, only: set[str] | None = None, *, strict: bool = False) -> list[CheckResult]:
    """Check every entry (or only the ids in ``only``) against the whole catalog."""
    results = []
    for entry in catalog:
        if only is not None and entry.id not in only:
            continue
        result = check_entry(entry, catalog)
        if strict:
            problems = [result.problem] if result.outcome == FAILED else []
            problems += lint_entry(entry)
            if problems:
                result = CheckResult(entry, FAILED, "; ".join(problems))
        results.append(result)
    return results
