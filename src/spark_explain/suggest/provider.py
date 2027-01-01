"""What a suggestion provider receives and the interface it implements.

A provider turns a :class:`Request` - the redacted excerpt and a summary of
the root cause - into a :class:`~spark_explain.suggest.schema.Suggestion`.
spark-explain does not depend on any particular model or service: the
built-in provider runs a command you configure, and other providers can be
added as plugins.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from ..analysis import Analysis
from ..excerpt import Excerpt
from ..matcher import Explained
from ..redact import Redactor
from .schema import ANSWER_SCHEMA, Suggestion

INSTRUCTIONS = """\
You are helping a data engineer understand why an Apache Spark or PySpark job failed.
You get a short excerpt of the job's log (lines are prefixed with file:line, and
secrets and personal data were replaced with markers like <ip> or <redacted>) and
the root cause spark-explain picked. Explain the most likely cause and what to try,
using exact Spark configuration names where they help. Only rely on what the excerpt
shows; if it is not enough, say so and give low confidence. Quote the log lines that
support your answer in "evidence", copied exactly from the excerpt without the
file:line prefix. Reply with a single JSON object that follows "answer_schema" and
nothing else."""


class ProviderError(Exception):
    """The provider could not produce a usable suggestion."""


@dataclass
class Request:
    excerpt: Excerpt
    root_cause: dict[str, Any]
    known_issue: dict[str, Any] | None = None

    def payload(self, previous_error: str | None = None) -> dict[str, Any]:
        """The JSON document sent to a provider."""
        doc: dict[str, Any] = {
            "instructions": INSTRUCTIONS,
            "answer_schema": ANSWER_SCHEMA,
            "root_cause": self.root_cause,
            "known_issue": self.known_issue,
            "excerpt": self.excerpt.text,
        }
        if previous_error:
            doc["previous_answer_error"] = (
                f"Your previous answer was rejected: {previous_error}. Reply again with one JSON object "
                "that follows answer_schema."
            )
        return doc


class Provider(Protocol):
    """Anything that can answer a :class:`Request`."""

    name: str

    def suggest(self, request: Request) -> Suggestion:
        """Return a validated suggestion or raise :class:`ProviderError`."""
        ...


def build_request(analysis: Analysis, explained: list[Explained], excerpt: Excerpt, redactor: Redactor) -> Request:
    root = analysis.root_cause
    if root is None:
        raise ValueError("there is no failure to ask about")
    summary = {
        "kind": root.kind,
        "type": root.type,
        "title": redactor.redact(root.title).text,
        "error_class": root.error_class,
        "sqlstate": root.sqlstate,
        "chain": [r.type for r in root.chain],
        "count": root.count,
    }
    best = explained[0].best if explained else None
    known = None
    if best is not None:
        # Tell the provider what the catalog already says so it can add to it, not repeat it.
        known = {"id": best.entry.id, "title": best.entry.title, "fixes": best.fixes}
    return Request(excerpt=excerpt, root_cause=summary, known_issue=known)
