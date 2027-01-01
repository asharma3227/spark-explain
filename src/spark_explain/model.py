"""Data shared by the parsers, the root-cause ranking and the reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

from .ingest import Line


@dataclass(eq=False)  # records are compared by identity; chains can be long
class ExceptionRecord:
    """One exception from a Java stack trace or a Python traceback.

    ``cause`` points at the next exception in the chain ("Caused by:" in
    Java, the wrapped Java error of a Py4JJavaError, the worker traceback of
    a PythonException), so the deepest cause is at the end of ``chain()``.
    """

    type: str  # fully qualified where the log gives it, e.g. java.lang.OutOfMemoryError
    message: str  # may span several lines
    line: Line  # where the exception header is
    language: str = "java"  # "java" or "python"
    frames: list[str] = field(default_factory=list)
    cause: ExceptionRecord | None = None
    suppressed: list[ExceptionRecord] = field(default_factory=list)
    thread: str | None = None
    level: str | None = None  # log level of the record that carried the trace
    quoted: bool = False  # rebuilt from a quote in another message, not a trace of its own
    start: int = 0  # first line of the block when it begins before the header (a Python traceback)
    end: int = 0  # number of the last line that belongs to this record's block
    error_class: str | None = None  # e.g. UNRESOLVED_COLUMN.WITH_SUGGESTION
    sqlstate: str | None = None  # e.g. 42703

    @property
    def short_type(self) -> str:
        return self.type.rsplit(".", 1)[-1]

    @property
    def first_line(self) -> str:
        return self.message.split("\n", 1)[0].strip()

    @property
    def headline(self) -> str:
        return f"{self.type}: {self.first_line}" if self.first_line else self.type

    def chain(self) -> list[ExceptionRecord]:
        """This exception followed by its causes, outermost first."""
        out: list[ExceptionRecord] = []
        node: ExceptionRecord | None = self
        while node is not None and all(node is not seen for seen in out):  # no cycles
            out.append(node)
            node = node.cause
        return out

    def deepest(self) -> ExceptionRecord:
        return self.chain()[-1]

    def walk(self) -> Iterator[ExceptionRecord]:
        """Every record reachable from this one: causes and suppressed exceptions."""
        for node in self.chain():
            yield node
            for sup in node.suppressed:
                yield from sup.walk()
