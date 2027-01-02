"""Read Spark logs from files, folders, gzip archives or standard input.

Output of ``yarn logs -applicationId ...`` is split into one log per
container and log type, named like ``app.log container_..._000003/stderr``,
so findings say which container they came from (``_000001`` is the
ApplicationMaster, which runs the driver in cluster mode).

Every line is cleaned before the parsers see it: terminal colour codes are
removed and the usual log4j / ISO-8601 prefix (timestamp, level, logger) is
split off, so a stack frame or exception header looks the same whether it
came from a driver log, an executor's stderr or a copy-paste from a notebook.
The original line number is kept so reports can point back at the file.

Memory stays bounded on very large logs: the first ``KEEP_ALL_LINES`` lines
of each input are all kept, and after that routine INFO, DEBUG and TRACE
lines are dropped as they are read unless they can be evidence of a failure.
Warnings, errors, the lines that continue them (stack frames, tracebacks)
and two lines of context before each kept line are always kept.
"""

from __future__ import annotations

import gzip
import io
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Iterable, Iterator

STDIN = "-"
STDIN_NAME = "<stdin>"

# How much of a file to sniff when deciding whether it is text.
_SNIFF_BYTES = 8192

# Lines of each input kept whatever they say; 0 keeps every line.
KEEP_ALL_LINES = 100_000
_QUIET_LEVELS = frozenset({"INFO", "DEBUG", "TRACE"})
_CONTEXT_LINES = 2
# Unprefixed lines kept after a kept line: frames, tracebacks, multi-line messages.
_MAX_CONTINUATION = 1000
# Words that make a routine line worth keeping: exceptions, exit codes, kills,
# lost executors and the other things the signal and trace parsers look for.
_EVIDENCE = re.compile(
    r"Exception|Error|Caused by|Traceback|[Ee]xit ?(?:code|status)|exitCode|[Kk]illed|[Ff]ailed|FAILED"
    r"|Lost (?:task|executor)|[Hh]eartbeat|Initial job has not accepted|No space left|Job aborted"
    r"|^Container: container_|^LogType:|^Log ?Contents:|^End of LogType:"
)

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]")

_LEVEL = r"(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL)"

# A logger name, but never an exception class: "ERROR java.io.IOException: x"
# must keep the exception in the message.
_LOGGER = r"(?![\w$.\-]*(?:Exception|Error|Throwable):)[\w$.\-]+"

# Spark's default log4j layout: "24/01/15 10:21:33 ERROR Executor: message"
_SPARK_PREFIX = re.compile(
    r"^\d{2}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s+" + _LEVEL + r"\s+(?:" + _LOGGER + r":\s)?"
)

# ISO timestamps, as written by log4j2 layouts, EMR, Kubernetes and most
# platforms:
#   2024-01-15 10:21:33,123 ERROR Executor: message
#   2024-01-15T10:21:33.123Z ERROR [task 1.0] org.apache.spark.executor.Executor - message
#   2024-01-15 10:21:33,123 ERROR [thread] executor.Executor (Logging.scala:logError(98)) - message
_ISO_PREFIX = re.compile(
    r"^\[?\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\]?\s+"
    r"(?:\[[^\]]*\]\s+)?"
    + _LEVEL
    + r"\s+(?:\[[^\]]*\]\s+)?"
    r"(?:" + _LOGGER + r"(?:\s+\((?:[^()]|\([^()]*\))*\))?(?::\s|\s+-\s)|-\s)?"
)

_PREFIXES = (_SPARK_PREFIX, _ISO_PREFIX)

# Airflow task logs: "[2024-01-15, 10:21:33 UTC] {spark_submit.py:521} INFO - <line>"
# (also "[2024-01-15 10:21:33,123]" and "[2024-01-15T10:21:33.123+0000]").
_AIRFLOW_PREFIX = re.compile(
    r"^\[\d{4}-\d{2}-\d{2}[ ,T][^\]]*\]\s+\{(?P<logger>[\w.\-]+):\d+\}\s+" + _LEVEL + r"\s+-\s?"
)
# Airflow loggers that relay another process's output line by line. Their
# level (always INFO) says nothing about the line, so the relayed line's own
# prefix decides; without one the line is a continuation, like a stack frame.
_RELAYS = re.compile(r"submit|subprocess|pod_manager|process_utils|logging_mixin|bash|docker|ssh")


@dataclass(frozen=True)
class Line:
    """One cleaned line of a log."""

    source: str
    number: int  # 1-based line number in the original input
    text: str  # the message, without colour codes or log prefix
    level: str | None = None  # log level from the prefix, if the line had one

    @property
    def where(self) -> str:
        return f"{self.source}:{self.number}"


@dataclass
class Log:
    """The cleaned lines of one input."""

    source: str
    lines: list[Line] = field(default_factory=list)
    read: int | None = None  # lines read, when some may have been skipped

    def __len__(self) -> int:
        return len(self.lines)

    @property
    def skipped(self) -> int:
        """Routine lines dropped while reading (see ``KEEP_ALL_LINES``)."""
        if self.read is not None:
            return self.read - len(self.lines)
        if not self.lines:  # a part of a split log: count the gaps in its line numbers
            return 0
        return self.lines[-1].number - self.lines[0].number + 1 - len(self.lines)

    @property
    def total(self) -> int:
        return len(self.lines) + self.skipped


def clean_line(raw: str) -> tuple[str, str | None]:
    """Return ``(text, level)`` for one raw log line.

    Leading whitespace is kept when there is no prefix, because it is how
    stack frames and indented traceback lines are recognised.
    """
    text = _ANSI.sub("", raw.rstrip("\r\n")).rstrip()
    airflow = _AIRFLOW_PREFIX.match(text)
    if airflow:
        text = text[airflow.end():]
        if not _RELAYS.search(airflow.group("logger")):
            return text, _normal_level(airflow.group("level"))
        inner, level = _strip_prefix(text)
        return inner, level
    return _strip_prefix(text)


def _normal_level(level: str) -> str:
    return "WARN" if level == "WARNING" else level


def _strip_prefix(text: str) -> tuple[str, str | None]:
    for pattern in _PREFIXES:
        m = pattern.match(text)
        if m:
            return text[m.end():], _normal_level(m.group("level"))
    return text, None


def parse_lines(source: str, raw_lines: Iterable[str], start: int = 1, keep_all: int = KEEP_ALL_LINES) -> Log:
    """Clean each line; past the first ``keep_all`` lines, drop routine ones."""
    log = Log(source)
    context: deque[Line] = deque(maxlen=_CONTEXT_LINES)
    continuation = 0  # unprefixed lines kept since the last prefixed kept line; -1 after a dropped line
    read = 0
    for number, raw in enumerate(raw_lines, start=start):
        read += 1
        text, level = clean_line(raw)
        line = Line(source, number, text, level)
        if not keep_all or read <= keep_all:
            log.lines.append(line)
            continue
        if level is None and 0 <= continuation < _MAX_CONTINUATION and text:
            keep, continuation = True, continuation + 1
        elif (level is not None and level not in _QUIET_LEVELS) or _EVIDENCE.search(text):
            keep, continuation = True, 0
        else:
            keep, continuation = False, -1
        if keep:
            log.lines.extend(context)
            context.clear()
            log.lines.append(line)
        else:
            context.append(line)
    log.read = read
    return log


_YARN_CONTAINER = re.compile(r"^Container: (?P<container>container_[\w]+) on (?P<host>\S+)\s*$")
_YARN_LOGTYPE = re.compile(r"^LogType:\s*(?P<type>\S+)\s*$")
_YARN_CONTENTS = re.compile(r"^Log ?Contents:\s*$")
_YARN_END = re.compile(r"^End of LogType:\s*\S*\s*$")


def split_yarn_aggregated(log: Log) -> list[Log] | None:
    """Split ``yarn logs`` output into one Log per container and log type.

    Returns None when the log is not in that format. Line numbers still
    refer to the original file.
    """
    if not any(_YARN_CONTAINER.match(line.text) for line in log.lines[:200]):
        return None
    parts: list[Log] = []
    container = logtype = None
    current: Log | None = None
    for line in log.lines:
        text = line.text
        if current is not None:
            if _YARN_END.match(text):
                if current.lines:
                    parts.append(current)
                current = None
            else:
                current.lines.append(Line(current.source, line.number, line.text, line.level))
            continue
        m = _YARN_CONTAINER.match(text)
        if m:
            container = m.group("container")
            continue
        m = _YARN_LOGTYPE.match(text)
        if m:
            logtype = m.group("type")
            continue
        if _YARN_CONTENTS.match(text) and container:
            current = Log(f"{log.source} {container}/{logtype or 'log'}")
    if current is not None and current.lines:  # file cut off before "End of LogType"
        parts.append(current)
    return parts


def expand(log: Log) -> list[Log]:
    """A log as read, or the logs it is made of."""
    return split_yarn_aggregated(log) or [log]


def _is_gzip(path: Path) -> bool:
    with path.open("rb") as fh:
        return fh.read(2) == b"\x1f\x8b"


def _looks_binary(path: Path) -> bool:
    with path.open("rb") as fh:
        chunk = fh.read(_SNIFF_BYTES)
    return b"\x00" in chunk


def _open_text(path: Path) -> IO[str]:
    if _is_gzip(path):
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace", newline="")


def _files_in(folder: Path) -> Iterator[Path]:
    """Regular, non-hidden files under ``folder``, in a stable order."""
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.is_file():
            yield path


def read_file(path: Path, source: str | None = None, keep_all: int = KEEP_ALL_LINES) -> Log:
    with _open_text(path) as fh:
        return parse_lines(source or str(path), fh, keep_all=keep_all)


def read_stream(stream: IO[str], source: str = STDIN_NAME, keep_all: int = KEEP_ALL_LINES) -> Log:
    return parse_lines(source, stream, keep_all=keep_all)


def read_inputs(
    names: Iterable[str], stdin: IO[str] | None = None, keep_all: int = KEEP_ALL_LINES
) -> list[Log]:
    """Read every named input. Folders are searched recursively.

    Files inside a folder that look binary (they contain NUL bytes and are
    not gzip) are skipped, so pointing the tool at a downloaded log bundle
    just works. A binary file named explicitly is still read.
    """
    logs: list[Log] = []
    for name in names:
        if name == STDIN:
            logs.extend(expand(read_stream(stdin if stdin is not None else sys.stdin, keep_all=keep_all)))
            continue
        path = Path(name)
        if path.is_dir():
            for child in _files_in(path):
                if not _is_gzip(child) and _looks_binary(child):
                    continue
                logs.extend(expand(read_file(child, keep_all=keep_all)))
        else:
            logs.extend(expand(read_file(path, keep_all=keep_all)))
    return logs
