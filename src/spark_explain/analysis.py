"""Turn parsed exceptions and signals into ranked findings and pick the root cause.

A failed job usually logs the same problem many times and wraps it in
several layers: a task fails four times, each attempt is logged, then the
job aborts with a ``SparkException`` whose cause is the task error, and a
``Py4JJavaError`` wraps that on the Python side. The ranking:

1. takes, from every exception chain, the deepest cause that is not a
   generic wrapper (``Job aborted``, ``Py4JJavaError``, ``ExecutionException``);
2. merges findings that are the same error, ignoring numbers, task ids and
   hosts, and counts the repeats;
3. scores each finding: specific exceptions beat wrappers, error classes
   beat plain messages, ERROR beats WARN, shutdown noise after the failure
   counts for little, and a container kill beats the generic job abort it
   caused.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import signals as sig
from .ingest import Line, Log
from .model import ExceptionRecord
from .traces import find_exceptions

# Exceptions that only wrap the real error.
_WRAPPER_TYPES = {
    "Py4JJavaError",
    "ExecutionException",
    "CompletionException",
    "InvocationTargetException",
    "UndeclaredThrowableException",
    "StreamingQueryException",
    "AirflowException",  # "Cannot execute: spark-submit ..." wraps the Spark failure
}
_WRAPPER_MESSAGES = re.compile(
    r"^(?:Job aborted\b|Writing job aborted|Task failed while writing rows|Exception thrown in awaitResult"
    r"|Failed to execute user defined function|An error occurred while calling"
    r"|\[(?:TASK_WRITE_FAILED|FAILED_EXECUTE_UDF|FAILED_READ_FILE\.NO_HINT|STREAM_FAILED)\])"
)
# Errors that follow a failure (the context shutting down) rather than cause it.
_NOISE_TYPES = {
    "InterruptedException",
    "ClosedChannelException",
    "RpcEnvStoppedException",
    "CancellationException",
    "ClosedByInterruptException",
}
_NOISE_MESSAGES = re.compile(
    r"Could not find CoarseGrainedScheduler|Cannot call methods on a stopped SparkContext"
    r"|SparkContext was shut down|cancelled because SparkContext was shut down|RpcEnv already stopped"
)

_SIGNAL_SCORES = {
    sig.CONTAINER_KILLED: 9.0,
    sig.HEARTBEAT_TIMEOUT: 6.0,
    sig.NO_RESOURCES: 5.5,
    sig.EXECUTOR_LOST: 5.0,
    sig.STAGE_FAILURE: 1.0,
}
_EXIT_CODE_SCORES = {"137": 8.0, "-104": 8.0, "-103": 7.5, "52": 8.0, "139": 7.0, "134": 6.0, "143": 5.0}

_LEVEL_SCORES = {"FATAL": 1.5, "ERROR": 1.0, None: 0.0, "WARN": -3.0, "INFO": -6.0, "DEBUG": -6.0, "TRACE": -6.0}

_NUMBERS = re.compile(r"0x[0-9a-fA-F]+|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|\d+")


def normalize(text: str) -> str:
    """Collapse the parts of a message that change between repeats of the same error."""
    return " ".join(_NUMBERS.sub("N", text).split())[:300]


def is_wrapper(record: ExceptionRecord) -> bool:
    return record.short_type in _WRAPPER_TYPES or bool(_WRAPPER_MESSAGES.match(record.first_line))


def is_noise(record: ExceptionRecord) -> bool:
    return record.short_type in _NOISE_TYPES or bool(_NOISE_MESSAGES.search(record.message))


def cause_of(top: ExceptionRecord) -> ExceptionRecord:
    """The member of a chain that best explains it.

    That is the deepest member that is not a wrapper, except that a bare
    cause with no message (``Caused by: java.util.concurrent.TimeoutException``)
    says less than the exception above it that explains what timed out.
    """
    chain = top.chain()
    specific = [r for r in chain if not is_wrapper(r)]
    if not specific:
        return chain[-1]
    with_message = [r for r in specific if r.first_line]
    return with_message[-1] if with_message else specific[-1]


@dataclass
class Finding:
    """One distinct problem found in the logs."""

    kind: str  # "exception" or "signal"
    line: Line  # the copy shown as evidence: thrown rather than quoted, with frames, best scored
    score: float
    count: int = 1
    record: ExceptionRecord | None = None  # the chain member chosen as the cause
    top: ExceptionRecord | None = None  # the outermost exception of that chain
    signal: sig.Signal | None = None

    @property
    def type(self) -> str:
        if self.record is not None:
            return self.record.type
        assert self.signal is not None
        return self.signal.kind

    @property
    def title(self) -> str:
        if self.record is not None:
            return _shorten(self.record.headline)
        assert self.signal is not None
        return self.signal.summary

    @property
    def message(self) -> str:
        if self.record is not None:
            return self.record.message
        assert self.signal is not None
        return self.signal.message

    @property
    def error_class(self) -> str | None:
        return self.record.error_class if self.record is not None else None

    @property
    def sqlstate(self) -> str | None:
        return self.record.sqlstate if self.record is not None else None

    @property
    def chain(self) -> list[ExceptionRecord]:
        return self.top.chain() if self.top is not None else []

    @property
    def key(self) -> tuple[str, ...]:
        if self.record is not None:
            return ("exception", self.record.short_type, normalize(self.record.first_line))
        assert self.signal is not None
        return ("signal", self.signal.kind, normalize(self.signal.summary))


@dataclass
class Analysis:
    """Everything found in a set of logs, best explanation first."""

    sources: list[str]
    lines: list[Line]
    exceptions: list[ExceptionRecord] = field(default_factory=list)
    signals: list[sig.Signal] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    total_lines: int = 0  # lines read, including routine ones skipped while reading
    skipped_lines: int = 0

    @property
    def root_cause(self) -> Finding | None:
        return self.findings[0] if self.findings else None

    @property
    def line_count(self) -> int:
        return self.total_lines or len(self.lines)


def _shorten(text: str, limit: int = 240) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _count_bonus(count: int) -> float:
    return min(math.log2(count), 2.0) if count > 1 else 0.0


def score_exception(top: ExceptionRecord, record: ExceptionRecord) -> float:
    score = 10.0
    if is_wrapper(record):
        score -= 8.0
    if is_noise(record):
        score -= 6.0
    if record.error_class:
        score += 3.0
    score += 0.5 * min(len(top.chain()) - 1, 3)
    score += _LEVEL_SCORES.get(record.level, 0.0)
    return score


def score_signal(signal: sig.Signal) -> float:
    if signal.kind == sig.EXIT_CODE:
        score = _EXIT_CODE_SCORES.get(signal.details["code"], 3.0)
    else:
        score = _SIGNAL_SCORES.get(signal.kind, 1.0)
    return score + _count_bonus(signal.count)


def _evidence_rank(f: Finding) -> tuple[bool, bool, float]:
    """Which copy of a repeated error to show: one that was thrown, with frames, then the best scored."""
    if f.record is None:
        return (True, False, f.score)
    return (not f.record.quoted, bool(f.record.frames), f.score)


def rank(exceptions: list[ExceptionRecord], signals: list[sig.Signal]) -> list[Finding]:
    merged: dict[tuple[str, ...], Finding] = {}
    order: dict[tuple[str, ...], int] = {}

    def add(finding: Finding) -> None:
        key = finding.key
        if key not in merged:
            merged[key] = finding
            order[key] = len(order)
            return
        kept = merged[key]
        kept.count += finding.count
        score = max(kept.score, finding.score)
        if _evidence_rank(finding) > _evidence_rank(kept):
            finding.count = kept.count
            merged[key] = kept = finding
        kept.score = score

    for top in exceptions:
        record = cause_of(top)
        add(Finding("exception", record.line, score_exception(top, record), record=record, top=top))
    for signal in signals:
        add(Finding("signal", signal.line, score_signal(signal), count=signal.count, signal=signal))

    findings = list(merged.values())
    for f in findings:
        if f.kind == "exception":
            f.score += _count_bonus(f.count)
    findings.sort(key=lambda f: (-f.score, order[f.key]))
    return findings


def analyze(logs: list[Log]) -> Analysis:
    result = Analysis(sources=[log.source for log in logs], lines=[])
    for log in logs:
        result.lines.extend(log.lines)
        result.total_lines += log.total
        result.skipped_lines += log.skipped
        result.exceptions.extend(find_exceptions(log.lines))
        result.signals.extend(sig.find(log.lines))
    result.findings = rank(result.exceptions, result.signals)
    return result
