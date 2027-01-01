"""Find Java exceptions and their cause chains in a log.

Handles what Spark actually prints:

* ``Exception in thread "main" ...`` and exceptions logged on the line after
  an ``ERROR Executor: Exception in task ...`` record;
* multi-line messages (query plans, embedded Python tracebacks);
* ``Caused by:`` chains, ``... 12 more`` and ``Suppressed:`` blocks, using
  indentation to tell which exception a nested ``Caused by:`` belongs to;
* the ``Driver stacktrace:`` section inside a job-abort message, including
  the task failure embedded in that message when no ``Caused by:`` follows;
* the ``: org.apache...`` form a Java error takes inside a Py4JJavaError;
* ``WARN TaskSetManager: Lost task 3.0 in stage 2.0 (TID 7) (...): <exception>``.
"""

from __future__ import annotations

import re

from .ingest import Line
from .model import ExceptionRecord

_NAME = r"(?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*"

_HEADER = re.compile(
    r"^(?P<indent>\s*)"
    r"(?:(?P<caused>Caused by:\s*)|(?P<suppressed>Suppressed:\s*)"
    r'|Exception in thread "(?P<thread>[^"]*)"\s+|(?P<py4j>:\s)'
    r"|(?P<lost>Lost task \S+ in stage \S+ \(TID \d+\)(?: \([^)]*\))?:\s))?"
    r"(?P<type>" + _NAME + r")"
    r"(?::\s?(?P<msg>.*))?$"
)
_FRAME = re.compile(r"^\s*at\s+(?P<frame>[^\s(]+\(.*)$")
_MORE = re.compile(r"^\s*\.\.\.\s*\d+\s+(?:more|common frames omitted)\s*$")
_DRIVER_STACKTRACE = re.compile(r"^\s*Driver stacktrace:\s*$")
_PY_FRAME = re.compile(r'^\s*File (?:"[^"]*", line \d+|<[^>]+>:\d+|/\S+:\d+)')
_IPY_SOURCE = re.compile(r"^(?:-*>|\s)\s*\d+(?:\s|$)")  # a numbered source line in a notebook traceback
_THROWABLE = re.compile(r"(?:Exception|Error|Throwable)$")

# A task failure quoted inside a job-abort message.
_EMBEDDED = re.compile(
    r"(?:most recent failure: Lost task \S+ in stage \S+ \(TID \d+\)(?: \([^)]*\))?:"
    r"|Most recent failure reason:)\s*"
    r"(?P<type>" + _NAME + r")(?::\s?(?P<msg>.*))?",
    re.DOTALL,
)

MAX_MESSAGE_LINES = 200


def is_frame(text: str) -> bool:
    """``\tat org.apache.spark...(File.scala:12)``"""
    return bool(_FRAME.match(text))


def _indent(m: re.Match[str]) -> int:
    return len(m.group("indent").expandtabs(4))


def _is_structural(text: str) -> bool:
    """A line that continues a trace but is not part of a message."""
    if _FRAME.match(text) or _MORE.match(text) or _DRIVER_STACKTRACE.match(text):
        return True
    m = _HEADER.match(text)
    return bool(m and (m.group("caused") or m.group("suppressed")))


def _next_non_blank(lines: list[Line], j: int) -> int:
    while j < len(lines) and not lines[j].text.strip():
        j += 1
    return j


def _in_python_traceback(lines: list[Line], i: int) -> bool:
    """True when line ``i`` ends a Python traceback rather than starting a Java trace."""
    if i >= 2 and not lines[i - 1].text.strip():
        # Notebooks (IPython) leave a blank line between the last frame's
        # numbered source lines and the exception line.
        prev = lines[i - 2]
        return prev.level is None and bool(_IPY_SOURCE.match(prev.text))
    # Walk back over the source and caret lines under the last frame. They are
    # indented, except in logs that strip indentation (Airflow relays do).
    for k in range(i - 1, max(i - 5, -1), -1):
        line = lines[k]
        if _PY_FRAME.match(line.text):
            return True
        if not line.text.strip() or line.level is not None or _FRAME.match(line.text):
            return False
    return False


def _read_message(lines: list[Line], j: int, first: str | None) -> tuple[str, int]:
    """Collect the message that starts on the header line; return it and the next index."""
    parts = [first.rstrip()] if first else []
    while j < len(lines) and len(parts) < MAX_MESSAGE_LINES:
        line = lines[j]
        text = line.text
        if line.level is not None or _is_structural(text):
            break
        m = _HEADER.match(text)
        if m and m.group("py4j"):
            break  # the Java error wrapped by a Py4JJavaError starts here
        if not text.strip():
            k = _next_non_blank(lines, j)
            if k < len(lines) and lines[k].level is None and _is_structural(lines[k].text):
                j = k
                break
            if k < len(lines) and lines[k].level is None and parts and _continues_python(lines, k):
                parts.append("")
                j += 1
                continue
            break
        parts.append(text.rstrip())
        j += 1
    while parts and not parts[-1].strip():
        parts.pop()
    return "\n".join(parts), j


def _continues_python(lines: list[Line], k: int) -> bool:
    """A blank line inside an embedded Python traceback (PythonException) does not end it."""
    text = lines[k].text
    return text.startswith("Traceback (most recent call last)") or bool(_PY_FRAME.match(text))


def _new_record(m: re.Match[str], line: Line, message: str, level: str | None) -> ExceptionRecord:
    return ExceptionRecord(
        type=m.group("type"),
        message=message,
        line=line,
        thread=m.group("thread"),
        level=level,
        end=line.number,
    )


def _embedded_cause(record: ExceptionRecord, task_frames: list[str]) -> ExceptionRecord | None:
    m = _EMBEDDED.search(record.message)
    if not m:
        return None
    cause = ExceptionRecord(
        type=m.group("type"),
        message=(m.group("msg") or "").strip(),
        line=record.line,
        frames=list(task_frames),
        level=record.level,
        quoted=True,
        end=record.end,
    )
    return cause


def _parse_block(lines: list[Line], i: int, level: str | None) -> tuple[ExceptionRecord, int]:
    m = _HEADER.match(lines[i].text)
    assert m is not None
    message, j = _read_message(lines, i + 1, m.group("msg"))
    top = _new_record(m, lines[i], message, level)
    # (indent width, innermost record of the chain printed at that width)
    tails: list[tuple[int, ExceptionRecord]] = [(_indent(m), top)]
    current = top
    task_frames: list[str] | None = None  # frames seen before "Driver stacktrace:"
    last = lines[i].number

    while j < len(lines):
        line = lines[j]
        text = line.text
        if line.level is not None:
            break
        if _FRAME.match(text):
            current.frames.append(_FRAME.match(text).group("frame").strip())  # type: ignore[union-attr]
        elif _MORE.match(text):
            pass
        elif _DRIVER_STACKTRACE.match(text):
            if current is top and task_frames is None:
                task_frames = list(top.frames)
        elif not text.strip():
            k = _next_non_blank(lines, j)
            if k < len(lines) and lines[k].level is None and _is_structural(lines[k].text):
                j = k
                continue
            break
        else:
            h = _HEADER.match(text)
            if not h or not (h.group("caused") or h.group("suppressed")):
                break
            message, nxt = _read_message(lines, j + 1, h.group("msg"))
            record = _new_record(h, line, message, level)
            width = _indent(h)
            if h.group("caused"):
                owner_i = max((n for n, (w, _) in enumerate(tails) if w <= width), default=0)
                owner = tails[owner_i][1]
                owner.cause = record
                tails = tails[:owner_i] + [(width, record)]
            else:
                owner_i = max((n for n, (w, _) in enumerate(tails) if w < width), default=0)
                tails[owner_i][1].suppressed.append(record)
                tails = tails[: owner_i + 1] + [(width, record)]
            current = record
            last = lines[nxt - 1].number
            j = nxt
            continue
        last = line.number
        j += 1

    for node in top.walk():
        node.end = last
    if top.cause is None:
        top.cause = _embedded_cause(top, task_frames if task_frames is not None else top.frames)
        if top.cause is not None and task_frames is not None:
            top.frames = top.frames[len(task_frames):]
    return top, j


def _starts_trace(lines: list[Line], i: int, m: re.Match[str]) -> bool:
    if m.group("caused") or m.group("suppressed") or m.group("py4j"):
        return True  # a chain whose head was cut off, or the Java side of a Py4JJavaError
    if _in_python_traceback(lines, i):
        return False
    if m.group("lost") or _THROWABLE.search(m.group("type")):
        return True
    # Any other dotted name counts only when stack frames follow it.
    _, j = _read_message(lines, i + 1, m.group("msg"))
    return j < len(lines) and bool(_FRAME.match(lines[j].text))


def parse(lines: list[Line]) -> list[ExceptionRecord]:
    """Every top-level Java exception in ``lines``, in the order they appear."""
    records: list[ExceptionRecord] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        m = _HEADER.match(line.text)
        if not m or not _starts_trace(lines, i, m):
            i += 1
            continue
        level = line.level
        if level is None and i > 0 and lines[i - 1].level is not None:
            level = lines[i - 1].level  # "ERROR Executor: Exception in task" then the trace
        record, i = _parse_block(lines, i, level)
        records.append(record)
    return records
