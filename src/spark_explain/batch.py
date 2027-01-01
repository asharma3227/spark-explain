"""Analyse several logs one by one (``--each``) and summarise them.

Reading a folder normally treats all of it as one job's logs and picks a
single root cause. With ``--each`` every log - every file, and every
container of a ``yarn logs`` dump - gets its own analysis, and the report
is a table of root causes with the causes grouped, so a folder of
executor logs or a night's worth of job logs can be read at a glance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from . import __version__
from .analysis import Analysis, analyze
from .catalog import Catalog
from .ingest import Log
from .matcher import Explained, explain
from .report import STATUS_EXPLAINED, STATUS_NO_FAILURE, status, to_dict
from .report_markdown import cell, code


@dataclass
class LogResult:
    source: str
    analysis: Analysis
    explained: list[Explained]

    @property
    def status(self) -> str:
        return status(self.explained)

    @property
    def root(self) -> Explained | None:
        return self.explained[0] if self.explained else None

    @property
    def entry_id(self) -> str | None:
        root = self.root
        return root.best.entry.id if root is not None and root.best is not None else None


@dataclass
class Cause:
    """One root cause and the logs that share it."""

    entry_id: str | None
    title: str
    sources: list[str]


def analyze_each(logs: list[Log], catalog: Catalog, limit: int = 1) -> list[LogResult]:
    results = []
    for log in logs:
        analysis = analyze([log])
        results.append(LogResult(log.source, analysis, explain(analysis, catalog, limit=limit)))
    return results


def group_causes(results: list[LogResult]) -> list[Cause]:
    """Root causes, most common first; logs explained by one entry are one cause."""
    causes: dict[str, Cause] = {}
    for r in results:
        root = r.root
        if root is None:
            continue
        if root.best is not None:
            key, title = root.best.entry.id, root.best.entry.title
        else:
            key, title = "?" + root.finding.title, root.finding.title
        cause = causes.setdefault(key, Cause(r.entry_id, title, []))
        cause.sources.append(r.source)
    return sorted(causes.values(), key=lambda c: -len(c.sources))  # stable: first seen wins ties


def _counts(results: list[LogResult]) -> tuple[int, int]:
    failed = sum(r.status != STATUS_NO_FAILURE for r in results)
    known = sum(r.status == STATUS_EXPLAINED for r in results)
    return failed, known


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _fit(text: str, width: int, *, keep_end: bool = False) -> str:
    if len(text) <= width:
        return text
    if keep_end:  # paths: the file name matters more than the folder
        return "..." + text[-(width - 3) :]
    return text[: width - 3] + "..."


def render_each_text(results: list[LogResult], width: int = 100) -> str:
    failed, known = _counts(results)
    out = [
        f"spark-explain {__version__}: {_plural(len(results), 'log')}, {failed} with a failure, "
        f"{known} explained by the catalog",
        "",
    ]
    if not results:
        return "\n".join(out).rstrip() + "\n"
    log_w = min(max(len(r.source) for r in results), 44)
    id_w = 11
    cause_w = max(width - log_w - id_w - 4, 20)
    out.append(f"{'LOG':<{log_w}}  {'ROOT CAUSE':<{cause_w}}  KNOWN ISSUE")
    for r in results:
        cause = r.root.finding.title if r.root is not None else "no failure found"
        out.append(
            f"{_fit(r.source, log_w, keep_end=True):<{log_w}}  {_fit(cause, cause_w):<{cause_w}}  "
            f"{r.entry_id or ('-' if r.root is not None else '')}".rstrip()
        )
    causes = group_causes(results)
    if causes:
        out += ["", "CAUSES"]
        n_w = max(len(_plural(len(c.sources), "log")) for c in causes)
        for c in causes:
            label = c.entry_id or "unknown"
            out.append(f"  {_plural(len(c.sources), 'log'):<{n_w}}  {label:<{id_w}}  {_fit(c.title, width - n_w - id_w - 6)}")
        out += ["", "Run spark-explain on one log for its full report."]
    return "\n".join(out) + "\n"


def render_each_json(results: list[LogResult]) -> str:
    failed, known = _counts(results)
    doc: dict[str, Any] = {
        "tool": "spark-explain",
        "version": __version__,
        "summary": {
            "logs": len(results),
            "failed": failed,
            "explained": known,
            "causes": [
                {"entry": c.entry_id, "title": c.title, "count": len(c.sources), "sources": c.sources}
                for c in group_causes(results)
            ],
        },
        "logs": [to_dict(r.analysis, r.explained) for r in results],
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def render_each_markdown(results: list[LogResult]) -> str:
    failed, known = _counts(results)
    if failed:
        heading = f"## spark-explain: {failed} of {_plural(len(results), 'log')} failed"
    else:
        heading = f"## spark-explain: no failure in {_plural(len(results), 'log')}"
    out = [heading, "", f"{known} explained by the catalog.", ""]
    if results:
        out += ["| Log | Root cause | Known issue |", "| --- | --- | --- |"]
        for r in results:
            if r.root is None:
                out.append(f"| {code(r.source)} | no failure found | |")
                continue
            best = r.root.best
            known_issue = f"{best.entry.id}: {cell(best.entry.title)}" if best else "-"
            out.append(f"| {code(r.source)} | {cell(code(r.root.finding.title))} | {known_issue} |")
        out.append("")
    causes = group_causes(results)
    if causes:
        out += ["### Causes", ""]
        for c in causes:
            label = f"**{c.entry_id}**" if c.entry_id else "**unknown**"
            out.append(f"- {label} {cell(c.title)}: {_plural(len(c.sources), 'log')}")
        out.append("")
    out.append(f"<sub>spark-explain {__version__}</sub>")
    return "\n".join(out) + "\n"
