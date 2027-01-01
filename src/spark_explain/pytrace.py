"""Find Python tracebacks and connect them to the Java errors they wrap.

PySpark failures are usually two stories glued together:

* on the driver, ``py4j.protocol.Py4JJavaError: An error occurred while
  calling o85.save.`` followed by ``: org.apache.spark.SparkException: ...``
  and the whole Java trace;
* from a UDF, a ``PythonException`` (Java side, or
  ``pyspark.errors.exceptions.captured.PythonException`` on the driver)
  whose message contains the worker's own Python traceback.

:func:`parse` reads the tracebacks, :func:`link` joins the Py4JJavaError to
its Java error and :func:`unwrap_python_exceptions` turns the worker
traceback inside a PythonException into that exception's cause, so the
deepest cause of the chain is the Python error in the user's code.
"""

from __future__ import annotations

import re

from .ingest import Line
from .model import ExceptionRecord

_TRACEBACK = re.compile(r"^\s*Traceback \(most recent call last\):\s*$")
_FILE = re.compile(r'^\s*File "(?P<file>[^"]*)", line (?P<line>\d+)(?:, in (?P<func>.+))?\s*$')
_EXC = re.compile(r"^(?P<type>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?::\s?(?P<msg>.*))?$")
_CHAINED = re.compile(
    r"^\s*(?:During handling of the above exception, another exception occurred:"
    r"|The above exception was the direct cause of the following exception:)\s*$"
)
_JAVA_FOLLOWS = re.compile(r"^:\s(?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*")

MAX_MESSAGE_LINES = 200


def _read_traceback(lines: list[Line], i: int) -> tuple[ExceptionRecord | None, int]:
    """Read one ``Traceback (most recent call last):`` block starting at ``i``."""
    frames: list[str] = []
    j = i + 1
    while j < len(lines):
        text = lines[j].text
        m = _FILE.match(text)
        if m:
            where = f"{m.group('file')}:{m.group('line')}"
            frames.append(f"{where} in {m.group('func')}" if m.group("func") else where)
        elif not frames or not text.strip():
            break
        elif not text.startswith(" ") and (_EXC.match(text) or not _FILE.match(lines[j - 1].text)):
            # Unindented: the exception line, unless it is the source line right
            # under a frame in a log that stripped indentation (Airflow does).
            break
        j += 1
    if j >= len(lines):
        return None, j
    m = _EXC.match(lines[j].text)
    if not m:
        return None, j
    header = lines[j]
    wraps_traceback = m.group("type").endswith("PythonException")
    parts = [m.group("msg").rstrip()] if m.group("msg") else []
    j += 1
    while j < len(lines) and len(parts) < MAX_MESSAGE_LINES:
        line = lines[j]
        text = line.text
        if line.level is not None or not text.strip() or _CHAINED.match(text) or _JAVA_FOLLOWS.match(text):
            break
        if _TRACEBACK.match(text) and not wraps_traceback:
            break
        parts.append(text.rstrip())
        j += 1
    while parts and not parts[0].strip():
        parts.pop(0)
    record = ExceptionRecord(
        type=m.group("type"),
        message="\n".join(parts),
        line=header,
        language="python",
        frames=frames,
        level=header.level,
        start=lines[i].number,
        end=lines[j - 1].number,
    )
    return record, j


def _skip_blank(lines: list[Line], j: int) -> int:
    while j < len(lines) and not lines[j].text.strip():
        j += 1
    return j


def parse(lines: list[Line]) -> list[ExceptionRecord]:
    """Every Python traceback in ``lines``. Chained tracebacks become one chain.

    Python prints the original exception first, so in ``During handling of
    the above exception`` chains the later exception is the outer one and
    the earlier one its cause.
    """
    found: list[ExceptionRecord] = []
    i = 0
    while i < len(lines):
        if not _TRACEBACK.match(lines[i].text):
            i += 1
            continue
        record, i = _read_traceback(lines, i)
        if record is None:
            continue
        while True:
            k = _skip_blank(lines, i)
            if k < len(lines) and _CHAINED.match(lines[k].text):
                k = _skip_blank(lines, k + 1)
                if k < len(lines) and _TRACEBACK.match(lines[k].text):
                    outer, nxt = _read_traceback(lines, k)
                    if outer is not None:
                        outer.cause = record
                        record, i = outer, nxt
                        continue
            break
        found.append(record)
    return found


def _message_lines(record: ExceptionRecord) -> list[Line]:
    """The record's message as Line objects, numbered from the header line."""
    return [
        Line(record.line.source, record.line.number + offset, text)
        for offset, text in enumerate(record.message.split("\n"))
    ]


def unwrap_python_exceptions(records: list[ExceptionRecord]) -> None:
    """Make the worker traceback inside a PythonException that exception's cause."""
    for top in records:
        for node in list(top.walk()):
            if node.cause is not None or not node.type.endswith("PythonException"):
                continue
            if "Traceback (most recent call last)" not in node.message:
                continue
            inner = parse(_message_lines(node))
            if inner:
                cause = inner[-1]
                for member in cause.chain():
                    member.level = node.level
                node.cause = cause


def _inside_java(record: ExceptionRecord, java: list[ExceptionRecord]) -> bool:
    src, number = record.line.source, record.line.number
    return any(j.line.source == src and j.line.number <= number <= j.end for j in java)


def link(python: list[ExceptionRecord], java: list[ExceptionRecord]) -> list[ExceptionRecord]:
    """Join each Py4JJavaError to the Java error printed after it.

    Returns every top-level exception, in log order, with the joined Java
    errors no longer listed on their own. Python tracebacks that are part
    of a Java exception's message (a PythonException logged by an executor)
    were already read with that exception and are dropped here.
    """
    python = [r for r in python if not _inside_java(r, java)]
    by_line = {(r.line.source, r.line.number): r for r in java if r.line.text.startswith(":")}
    joined: set[int] = set()
    for record in python:
        for node in record.chain():
            if not node.type.endswith("Py4JJavaError") or node.cause is not None:
                continue
            last = node.line.number + node.message.count("\n") + 1
            for number in range(node.line.number + 1, last + 2):
                target = by_line.get((node.line.source, number))
                if target is not None and id(target) not in joined:
                    node.cause = target
                    joined.add(id(target))
                    break
    merged = [r for r in java if id(r) not in joined] + python
    merged.sort(key=lambda r: (r.line.source, r.line.number))
    return merged

