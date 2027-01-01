"""Build a short, redacted excerpt of a log around its root cause.

This is what a suggestion provider sees: never the whole log, only the
lines that matter, with secrets and personal data replaced. It contains

* a few lines of context before the root cause;
* the root cause's exception block - every exception header and message
  line in the chain, and the first frames under each exception;
* the line of every failure signal (container kills, exit codes, ...);
* the first line of the other top findings.

Lines keep their number and file name (not the full path) so answers can
quote them, and gaps are marked with ``...``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .analysis import Analysis
from .ingest import Line
from .javatrace import is_frame
from .redact import Redactor

CONTEXT_LINES = 3
MAX_FRAMES = 6
MAX_LINES = 150
MAX_CHARS = 12_000


@dataclass
class ExcerptLine:
    source: str  # file name only
    number: int
    text: str  # redacted


@dataclass
class Excerpt:
    lines: list[ExcerptLine]
    redactions: Counter[str] = field(default_factory=Counter)
    truncated: bool = False

    @property
    def text(self) -> str:
        out: list[str] = []
        previous: ExcerptLine | None = None
        for line in self.lines:
            if previous is not None and (previous.source != line.source or line.number != previous.number + 1):
                out.append("...")
            out.append(f"{line.source}:{line.number}| {line.text}")
            previous = line
        if self.truncated:
            out.append("... (excerpt truncated)")
        return "\n".join(out)

    def __len__(self) -> int:
        return len(self.lines)


def _block_lines(analysis: Analysis, by_key: dict[tuple[str, int], Line], max_frames: int) -> list[Line]:
    root = analysis.root_cause
    if root is None or root.top is None:
        return []
    top = root.top
    source = top.line.source
    # A Python traceback starts above its exception line, and a chained
    # traceback above that.
    first = min((m.start or m.line.number) for m in root.chain if m.line.source == source and m.line.number <= top.end)
    picked: list[Line] = []
    frames_in_a_row = 0
    for number in range(first, top.end + 1):
        line = by_key.get((source, number))
        if line is None:
            continue
        if is_frame(line.text):
            frames_in_a_row += 1
            if frames_in_a_row > max_frames:
                continue
        else:
            frames_in_a_row = 0
        picked.append(line)
    # A Py4J chain continues in the Java block printed after the Python traceback.
    for member in root.chain[1:]:
        if member.line.source == source and member.line.number > top.end:
            for number in range(member.line.number, member.end + 1):
                line = by_key.get((source, number))
                if line is not None and not (is_frame(line.text) and number > member.line.number + max_frames):
                    picked.append(line)
    return picked


def root_cause_lines(analysis: Analysis, max_frames: int = MAX_FRAMES) -> list[Line]:
    """The lines of the root cause's exception chain, with long runs of frames cut."""
    by_key = {(line.source, line.number): line for line in analysis.lines}
    return _block_lines(analysis, by_key, max_frames)


def build_excerpt(
    analysis: Analysis,
    redactor: Redactor | None = None,
    *,
    context: int = CONTEXT_LINES,
    max_frames: int = MAX_FRAMES,
    max_lines: int = MAX_LINES,
    max_chars: int = MAX_CHARS,
) -> Excerpt:
    redactor = redactor or Redactor()
    by_key = {(line.source, line.number): line for line in analysis.lines}
    order = {source: n for n, source in enumerate(analysis.sources)}
    chosen: dict[tuple[str, int], Line] = {}

    def add(line: Line | None) -> None:
        if line is not None:
            chosen[(line.source, line.number)] = line

    root = analysis.root_cause
    if root is not None:
        start = root.top.line if root.top is not None else root.line
        first = (root.top.start or start.number) if root.top is not None else start.number
        for number in range(first - context, first):
            add(by_key.get((start.source, number)))
        for line in _block_lines(analysis, by_key, max_frames):
            add(line)
        if root.top is None:  # a signal: show what follows it too
            for number in range(root.line.number, root.line.number + context + 1):
                add(by_key.get((root.line.source, number)))
    for signal in analysis.signals[:10]:
        add(signal.line)
    for finding in analysis.findings[1:6]:
        add(finding.line)

    ordered = sorted(chosen.values(), key=lambda l: (order.get(l.source, 0), l.number))
    redactions: Counter[str] = Counter()
    lines: list[ExcerptLine] = []
    size = 0
    truncated = False
    for line in ordered:
        red = redactor.redact(line.text.rstrip())
        text = red.text if len(red.text) <= 1000 else red.text[:1000] + " ..."
        if len(lines) >= max_lines or size + len(text) > max_chars:
            truncated = True
            break
        redactions.update(red.counts)
        lines.append(ExcerptLine(Path(line.source).name, line.number, text))
        size += len(text) + 16
    return Excerpt(lines, redactions, truncated)
