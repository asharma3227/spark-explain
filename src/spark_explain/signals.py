"""Failures that show up in a log without an exception of their own.

When YARN or Kubernetes kills an executor there is no stack trace to read:
the evidence is a line from the scheduler or the resource manager. These
are the lines this module recognises:

* ``Job aborted due to stage failure: Task 3 in stage 2.0 failed 4 times``
* ``ExecutorLostFailure (executor 7 exited caused by one of the running tasks) Reason: ...``
* ``Lost executor 7 on host: ...``
* ``Container killed by YARN for exceeding physical memory limits. 11.1 GB of 11 GB physical memory used.``
* ``... is running 1.2GB beyond the 'PHYSICAL' memory limit. Current usage: 5.2 GB of 4 GB physical memory used``
* ``Container exited with a non-zero exit code 137`` / ``exit code 137(SIGKILL, possible container OOM)``
* ``Executor heartbeat timed out after 125000 ms`` / ``no recent heartbeats: 125000 ms exceeds timeout``
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ingest import Line

STAGE_FAILURE = "stage_failure"
EXECUTOR_LOST = "executor_lost"
CONTAINER_KILLED = "container_killed"
EXIT_CODE = "exit_code"
HEARTBEAT_TIMEOUT = "heartbeat_timeout"
NO_RESOURCES = "no_resources"

KINDS = (STAGE_FAILURE, EXECUTOR_LOST, CONTAINER_KILLED, EXIT_CODE, HEARTBEAT_TIMEOUT, NO_RESOURCES)

_SIZE = r"[\d.]+\s?[KMGTP]?i?B"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        CONTAINER_KILLED,
        re.compile(
            r"Container killed by YARN for exceeding (?:\w+ )?memory limits?\.?\s*"
            r"(?P<used>" + _SIZE + r") of (?P<limit>" + _SIZE + r") (?P<memory>physical|virtual) memory used",
            re.IGNORECASE,
        ),
    ),
    (
        CONTAINER_KILLED,
        re.compile(
            r"running (?:[\d.]+\s?[KMGT]?B )?beyond the '(?P<memory>PHYSICAL|VIRTUAL)' memory limit\."
            r"\s*Current usage: (?P<used>" + _SIZE + r") of (?P<limit>" + _SIZE + r")",
            re.IGNORECASE,
        ),
    ),
    (
        EXECUTOR_LOST,
        re.compile(
            r"ExecutorLostFailure \(executor (?P<executor>\S+) exited(?P<by_task> caused by one of the running tasks)?\)"
            r"\s*Reason:\s*(?P<reason>.*)"
        ),
    ),
    (
        EXECUTOR_LOST,
        re.compile(r"Lost executor (?P<executor>\S+) on (?P<host>[^\s:]+):\s*(?P<reason>.*)"),
    ),
    (
        HEARTBEAT_TIMEOUT,
        re.compile(
            r"(?:Executor heartbeat|[Hh]eartbeat) timed out after (?P<ms>\d+) ms"
            r"|with no recent heartbeats: (?P<ms2>\d+) ms exceeds timeout"
        ),
    ),
    (
        # Logged every few seconds while the job waits for executors; the job never fails by itself.
        NO_RESOURCES,
        re.compile(r"Initial job has not accepted any resources"),
    ),
    (
        STAGE_FAILURE,
        re.compile(
            r"Job aborted due to stage failure: Task (?P<task>\d+) in stage (?P<stage>[\d.]+) "
            r"failed (?P<attempts>\d+) times?"
        ),
    ),
    (
        STAGE_FAILURE,
        re.compile(
            r"Job aborted due to stage failure: (?P<stage_name>\w+Stage \d+) \(.*?\) has failed the maximum "
            r"allowable number of times: (?P<attempts>\d+)"
        ),
    ),
]

_EXIT = re.compile(
    r"\b(?:exit(?:ed)?(?: with)?(?: a)?(?: non-zero)? (?:exit )?(?:code|status)|exitCode)\b\s*[:=]?\s*(?P<code>-?\d+)",
    re.IGNORECASE,
)

# What the usual non-zero exit codes mean for a Spark container.
EXIT_CODES = {
    "1": "the process failed with an uncaught error",
    "50": "an uncaught exception reached the executor (SparkExitCode.UNCAUGHT_EXCEPTION)",
    "52": "the executor ran out of memory (SparkExitCode.OOM)",
    "134": "the JVM aborted (SIGABRT), often a native crash",
    "137": "the container was killed with SIGKILL, usually by the OOM killer or the resource manager",
    "139": "the process crashed with a segmentation fault (SIGSEGV), often in native or Python code",
    "143": "the container was stopped with SIGTERM, usually by YARN or Kubernetes (preemption, memory limit, or shutdown)",
    "-100": "YARN released the container, often because its node was lost or decommissioned",
    "-102": "YARN preempted the container to give its resources to another queue",
    "-103": "YARN killed the container for exceeding its virtual memory limit",
    "-104": "YARN killed the container for exceeding its physical memory limit",
}


@dataclass
class Signal:
    """A failure line that is not an exception."""

    kind: str
    line: Line
    details: dict[str, str] = field(default_factory=dict)
    count: int = 1

    @property
    def message(self) -> str:
        return self.line.text.strip()

    @property
    def summary(self) -> str:
        d = self.details
        if self.kind == CONTAINER_KILLED:
            return f"Container killed for exceeding its {d['memory'].lower()} memory limit: {d['used']} of {d['limit']} used"
        if self.kind == EXIT_CODE:
            meaning = EXIT_CODES.get(d["code"])
            return f"Exit code {d['code']}" + (f": {meaning}" if meaning else "")
        if self.kind == EXECUTOR_LOST:
            return f"Executor {d['executor']} lost: {d.get('reason', '').strip()}".rstrip(": ")
        if self.kind == HEARTBEAT_TIMEOUT:
            return f"Executor heartbeat timed out after {int(d['ms']) // 1000} s"
        if self.kind == NO_RESOURCES:
            return "The job was never given an executor with enough free cores and memory to run a task"
        if self.kind == STAGE_FAILURE:
            if "task" in d:
                return f"Task {d['task']} in stage {d['stage']} failed {d['attempts']} times"
            return f"{d['stage_name']} failed {d['attempts']} times"
        return self.message


def _match_line(line: Line) -> list[Signal]:
    out: list[Signal] = []
    seen_kinds: set[str] = set()
    for kind, pattern in _PATTERNS:
        if kind in seen_kinds:
            continue
        m = pattern.search(line.text)
        if m:
            details = {k.rstrip("2"): v for k, v in m.groupdict().items() if v is not None}
            out.append(Signal(kind, line, details))
            seen_kinds.add(kind)
    m = _EXIT.search(line.text)
    if m and m.group("code") != "0":
        out.append(Signal(EXIT_CODE, line, {"code": m.group("code")}))
    return out


def _key(signal: Signal) -> tuple[str, ...]:
    d = signal.details
    if signal.kind == CONTAINER_KILLED:
        return (signal.kind, d.get("memory", "").lower())
    if signal.kind == EXIT_CODE:
        return (signal.kind, d["code"])
    if signal.kind == STAGE_FAILURE:
        return (signal.kind, d.get("stage", d.get("stage_name", "")))
    if signal.kind == EXECUTOR_LOST:
        return (signal.kind, d["executor"])
    return (signal.kind,)


def find(lines: list[Line]) -> list[Signal]:
    """Signals in ``lines``, one per distinct failure, with repeats counted.

    The same container kill is usually reported three or four times (by
    YARN, the allocator, the scheduler and in the job-abort message); the
    first line is kept as evidence and the rest are counted.
    """
    found: dict[tuple[str, ...], Signal] = {}
    for line in lines:
        for signal in _match_line(line):
            key = _key(signal)
            if key in found:
                found[key].count += 1
            else:
                found[key] = signal
    return list(found.values())
