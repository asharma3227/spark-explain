"""A Markdown report, for pull request comments, issues and CI job summaries."""

from __future__ import annotations

from urllib.parse import urlparse

from . import __version__
from .analysis import Analysis, Finding
from .matcher import Explained, MatchResult
from .report import MAX_FRAMES
from .suggest.evidence import Checked


def code(text: str) -> str:
    """Inline code that survives backticks in the text."""
    text = " ".join(text.split())
    fence = "``" if "`" in text else "`"
    pad = " " if fence == "``" else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _where(f: Finding) -> str:
    seen = f", seen {f.count} times" if f.count > 1 else ""
    return f"{code(f.line.where)}{seen}"


def _link(url: str) -> str:
    parsed = urlparse(url)
    name = parsed.path.rstrip("/").rsplit("/", 1)[-1] or parsed.netloc
    if parsed.fragment:
        name += f"#{parsed.fragment}"
    return f"[{parsed.netloc}/…/{name}]({url})" if "/" in parsed.path.strip("/") else f"[{parsed.netloc}]({url})"


def _known_issue(match: MatchResult) -> list[str]:
    e = match.entry
    out = [f"### {e.id}: {e.title}", "", f"_Category: {e.category}_", "", match.explanation, ""]
    if match.causes:
        out += ["**Likely causes**", ""] + [f"- {c}" for c in match.causes] + [""]
    out += ["**What to try**", ""] + [f"{n}. {fix}" for n, fix in enumerate(match.fixes, 1)] + [""]
    if e.docs:
        out += ["**Read more:** " + " · ".join(_link(u) for u in e.docs), ""]
    return out


def _suggestion(checked: Checked, provider: str) -> list[str]:
    s = checked.suggestion
    out = [
        f"### AI suggestion ({provider} provider, confidence: {checked.confidence})",
        "",
        "> [!NOTE]",
        "> Not from the catalog. Check it before acting.",
        "",
        f"**{s.summary}**",
        "",
        s.cause,
        "",
        "**What to try**",
        "",
    ] + [f"{n}. {fix}" for n, fix in enumerate(s.fixes, 1)] + [""]
    if checked.supported:
        out += ["**Evidence from the log**", "", "```text", *checked.supported, "```", ""]
    if not checked.grounded:
        out += ["_None of the quoted evidence appears in the log, so treat this as a guess._", ""]
    return out


def render_markdown(
    analysis: Analysis,
    explained: list[Explained],
    top: int = 5,
    suggestion: Checked | None = None,
    provider: str = "",
) -> str:
    n = len(analysis.sources)
    what = code(analysis.sources[0]) if n == 1 else f"{n} logs"
    footer = f"<sub>spark-explain {__version__} · {what} · {analysis.line_count:,} lines</sub>"
    if not explained:
        return "\n".join(["## spark-explain: no failure found", "", "No exceptions, container kills or stage failures in the log.", "", footer]) + "\n"

    root = explained[0]
    f = root.finding
    title = root.best.entry.title if root.best else "unknown failure"
    out = [f"## spark-explain: {title}", "", f"**Root cause:** {code(f.title)}  ", f"at {_where(f)}"]
    if len(f.chain) > 1:
        out[-1] += "  "
        out.append("via " + " → ".join(code(r.short_type) for r in f.chain))
    if f.error_class:
        state = f" (SQLSTATE {code(f.sqlstate)})" if f.sqlstate else ""
        out[-1] += "  "
        out.append(f"error class {code(f.error_class)}{state}")
    out.append("")
    frames = f.record.frames[:MAX_FRAMES] if f.record is not None else []
    if frames:
        out += ["<details><summary>Top frames</summary>", "", "```text", *frames, "```", "", "</details>", ""]

    if root.best:
        out += _known_issue(root.best)
    else:
        out += [
            "No catalog entry matches this failure yet. If you find the fix, please "
            "[add an entry](https://github.com/asharma3227/spark-explain/blob/main/CONTRIBUTING.md).",
            "",
        ]
    if suggestion is not None:
        out += _suggestion(suggestion, provider)

    others = explained[1 : 1 + top]
    if others:
        out += ["### Other findings", "", "| Finding | Where | Known issue |", "| --- | --- | --- |"]
        for item in others:
            of = item.finding
            known = f"{item.best.entry.id}: {cell(item.best.entry.title)}" if item.best else ""
            out.append(f"| {cell(of.title)} | {cell(_where(of))} | {known} |")
        out.append("")
    out.append(footer)
    return "\n".join(out) + "\n"
