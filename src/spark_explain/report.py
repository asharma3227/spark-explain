"""Reports: a readable text report and a stable JSON document."""

from __future__ import annotations

import json
import textwrap
from typing import Any

from . import __version__
from .analysis import Analysis, Finding
from .matcher import Explained, MatchResult
from .suggest.evidence import Checked

STATUS_EXPLAINED = "explained"  # a root cause was found and a catalog entry matches it
STATUS_UNEXPLAINED = "unexplained"  # a root cause was found but no entry matches
STATUS_NO_FAILURE = "no_failure"

MAX_FRAMES = 5
MAX_MESSAGE_LINES = 20


def status(explained: list[Explained]) -> str:
    if not explained:
        return STATUS_NO_FAILURE
    return STATUS_EXPLAINED if explained[0].best else STATUS_UNEXPLAINED


# --- JSON -------------------------------------------------------------------


def _match_dict(match: MatchResult) -> dict[str, Any]:
    e = match.entry
    return {
        "id": e.id,
        "title": e.title,
        "category": e.category,
        "explanation": match.explanation,
        "causes": match.causes,
        "fixes": match.fixes,
        "docs": list(e.docs),
        "values": match.values,
    }


def _finding_dict(item: Explained) -> dict[str, Any]:
    f = item.finding
    frames = f.record.frames[:MAX_FRAMES] if f.record is not None else []
    return {
        "kind": f.kind,
        "type": f.type,
        "title": f.title,
        "message": "\n".join(f.message.splitlines()[:MAX_MESSAGE_LINES]),
        "error_class": f.error_class,
        "sqlstate": f.sqlstate,
        "where": {"source": f.line.source, "line": f.line.number},
        "count": f.count,
        "score": round(f.score, 2),
        "chain": [
            {"type": r.type, "message": r.first_line, "error_class": r.error_class} for r in f.chain
        ],
        "frames": frames,
        "details": dict(f.signal.details) if f.signal is not None else {},
        "known_issue": _match_dict(item.best) if item.best else None,
        "also_matches": [m.entry.id for m in item.matches[1:]],
    }


def _suggestion_dict(checked: Checked, provider: str) -> dict[str, Any]:
    return {
        "provider": provider,
        **checked.suggestion.to_dict(),
        "confidence": checked.confidence,
        "provider_confidence": checked.suggestion.confidence,
        "grounded": checked.grounded,
        "supported_evidence": checked.supported,
        "unsupported_evidence": checked.unsupported,
    }


def to_dict(
    analysis: Analysis,
    explained: list[Explained],
    suggestion: Checked | None = None,
    provider: str = "",
) -> dict[str, Any]:
    return {
        "tool": "spark-explain",
        "version": __version__,
        "status": status(explained),
        "sources": analysis.sources,
        "lines": analysis.line_count,
        "lines_skipped": analysis.skipped_lines,
        "root_cause": _finding_dict(explained[0]) if explained else None,
        "suggestion": _suggestion_dict(suggestion, provider) if suggestion else None,
        "other_findings": [_finding_dict(item) for item in explained[1:]],
    }


def render_json(
    analysis: Analysis, explained: list[Explained], suggestion: Checked | None = None, provider: str = ""
) -> str:
    return json.dumps(to_dict(analysis, explained, suggestion, provider), indent=2, ensure_ascii=False) + "\n"


# --- text -------------------------------------------------------------------


def _wrap(text: str, indent: str, width: int, first: str | None = None) -> list[str]:
    return textwrap.wrap(
        text,
        width=width,
        initial_indent=first if first is not None else indent,
        subsequent_indent=indent,
        break_long_words=False,
        break_on_hyphens=False,
    ) or [indent.rstrip()]


def _where(f: Finding) -> str:
    seen = f", seen {f.count} times" if f.count > 1 else ""
    return f"{f.line.where}{seen}"


def _header(analysis: Analysis) -> str:
    n = len(analysis.sources)
    what = analysis.sources[0] if n == 1 else f"{n} logs"
    skipped = f" ({analysis.skipped_lines:,} routine lines skipped)" if analysis.skipped_lines else ""
    return f"spark-explain {__version__}: {what}, {analysis.line_count:,} lines{skipped}"


def _known_issue(match: MatchResult, width: int) -> list[str]:
    e = match.entry
    out = [f"KNOWN ISSUE  {e.id}  {e.title}  [{e.category}]"]
    out += _wrap(match.explanation, "  ", width)
    if match.causes:
        out += ["", "  Likely causes"]
        for cause in match.causes:
            out += _wrap(cause, "      ", width, first="    - ")
    out += ["", "  What to try"]
    for n, fix in enumerate(match.fixes, 1):
        out += _wrap(fix, "       ", width, first=f"    {n}. ")
    if e.docs:
        out += ["", "  Read more"] + [f"    {url}" for url in e.docs]
    return out


def _suggestion(checked: Checked, provider: str, width: int) -> list[str]:
    s = checked.suggestion
    out = [
        f"AI SUGGESTION  ({provider} provider, confidence: {checked.confidence})",
        "  Not from the catalog: check it before acting.",
        "",
    ]
    out += _wrap(s.summary, "  ", width)
    out += [""] + _wrap(s.cause, "  ", width)
    out += ["", "  What to try"]
    for n, fix in enumerate(s.fixes, 1):
        out += _wrap(fix, "       ", width, first=f"    {n}. ")
    if checked.supported:
        out += ["", "  Evidence from the log"] + [f"    > {q}" for q in checked.supported]
    if not checked.grounded:
        out += [""] + _wrap(
            "None of the quoted evidence appears in the log, so treat this suggestion as a guess.", "  ", width
        )
    elif checked.unsupported:
        out += ["", "  Quotes not found in the log (ignored)"] + [f"    > {q}" for q in checked.unsupported]
    return out


def render_text(
    analysis: Analysis,
    explained: list[Explained],
    width: int = 88,
    top: int = 5,
    suggestion: Checked | None = None,
    provider: str = "",
) -> str:
    lines = [_header(analysis), ""]
    if not explained:
        lines.append("No failure found: no exceptions, container kills or stage failures in the log.")
        return "\n".join(lines) + "\n"

    root = explained[0]
    f = root.finding
    lines.append("ROOT CAUSE")
    lines += _wrap(f.title, "    ", width, first="  ")
    lines.append(f"  at {_where(f)}")
    if len(f.chain) > 1:
        lines.append("  via " + " -> ".join(r.short_type for r in f.chain))
    if f.error_class:
        state = f" (SQLSTATE {f.sqlstate})" if f.sqlstate else ""
        lines.append(f"  error class {f.error_class}{state}")
    frames = f.record.frames[:MAX_FRAMES] if f.record is not None else []
    if frames:
        lines.append("  top frames")
        lines += [f"    {frame}" for frame in frames]
    lines.append("")

    if root.best:
        lines += _known_issue(root.best, width)
    else:
        lines += _wrap(
            "No catalog entry matches this failure yet. If you find the fix, please add an entry "
            "so the next person gets the answer (see CONTRIBUTING.md).",
            "  ",
            width,
            first="UNKNOWN  ",
        )

    if suggestion is not None:
        lines += [""] + _suggestion(suggestion, provider, width)

    others = explained[1 : 1 + top]
    if others:
        lines += ["", "OTHER FINDINGS"]
        for item in others:
            of = item.finding
            tag = f"  [{item.best.entry.id}]" if item.best else ""
            lines += _wrap(f"{of.title} ({_where(of)}){tag}", "      ", width, first="  - ")
    return "\n".join(lines).rstrip() + "\n"
