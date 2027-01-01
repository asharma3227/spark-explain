"""Draft a catalog entry for a failure the catalog does not explain yet.

``spark-explain catalog new LOG`` reads the log the usual way and writes a
YAML entry for its root cause: match rules taken from the exception, a
message pattern whose names, numbers and paths are generalised, a guessed
category and the failing part of the log as the example, redacted so the
file can be committed. The words - title, explanation, causes, fixes -
are left as TODO for a person to write.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import yaml

from .analysis import Analysis
from .catalog import CATEGORIES, Catalog, Entry, parse_entry
from .excerpt import root_cause_lines
from .model import ExceptionRecord
from .redact import Redactor
from .selftest import CheckResult, check_entry

DEFAULT_PREFIX = "SPK-TEAM"
EXAMPLE_FRAMES = 3
EXAMPLE_LINES = 40
MESSAGE_CHARS = 100

# First hint that fits the exception type and message wins.
_CATEGORY_HINTS = (
    ("memory", r"OutOfMemory|GC overhead|memoryOverhead|exceeding memory|exit code 137|maxResultSize"),
    ("shuffle", r"Shuffle|FetchFailed"),
    ("serialization", r"Serializ|Kryo|pickl"),
    ("dependency", r"ClassNotFound|NoClassDefFound|NoSuchMethod|NoSuchField|ModuleNotFound|ImportError"),
    ("schema", r"AnalysisException|UNRESOLVED|[Ss]chema|column"),
    ("permissions", r"AccessDenied|Forbidden|\b403\b|Permission|Unauthori[sz]ed|\b401\b"),
    ("streaming", r"Streaming|Kafka|[Cc]heckpoint"),
    ("storage", r"FileNotFound|No space left|IOException|FileSystem|\b(?:s3a?|hdfs|abfss?|gs)://"),
    ("cluster", r"ExecutorLost|[Ee]xecutor lost|[Hh]eartbeat|[Cc]ontainer|RpcTimeout|TimeoutException"),
    ("python", r"PythonException|Python worker"),
)

# Parts of a message that change from one run to the next.
_VARIABLE = re.compile(
    r"(?P<marker><[a-z][\w-]*>)"  # left by redaction, such as <ip>
    r"|(?P<backtick>`[^`]*`)"
    r"|(?P<single>'[^']*')"
    r'|(?P<double>"[^"]*")'
    r"|(?P<uri>\b[a-z][a-z0-9+.-]*://\S+)"
    r"|(?P<path>(?<![\w/])/[\w.@:=-]+(?:/[\w.@:=-]*)+)"
    r"|(?P<number>(?<![\w.])\d+(?:[.,_:]\d+)*(?![\w]))"
    r"|(?P<word>\b(?=[A-Za-z_-]*\d)[\w-]+\b)"
)
_GENERIC = {
    "marker": r"\S+",
    "backtick": "`[^`]+`",
    "single": "'[^']+'",
    "double": '"[^"]+"',
    "uri": r"\S+",
    "path": r"\S+",
    "number": r"[\d.,:]+",
    "word": r"[\w-]+",
}
_QUOTED = {"backtick": "`(?P<value>[^`]+)`", "single": "'(?P<value>[^']+)'", "double": '"(?P<value>[^"]+)"'}
_SPECIAL = re.compile(r"([\\.^$*+?{}\[\]|()])")
_ERROR_CLASS_PREFIX = re.compile(r"^\[[A-Z0-9_.]+\]\s*")
_SQLSTATE = re.compile(r"\s*SQLSTATE: \w+;?\s*$")


class DraftError(Exception):
    """The log has nothing to draft an entry from."""


@dataclass
class Draft:
    entry_id: str
    text: str  # the YAML file
    entry: Entry
    check: CheckResult
    already: Entry | None  # a catalog entry that already explains the root cause


def _escape(text: str) -> str:
    """Escape regex syntax, but not spaces or dashes, so the pattern stays readable."""
    return _SPECIAL.sub(r"\\\1", text)


def _cut(text: str, room: int) -> str:
    if len(text) <= room:
        return text
    space = text.rfind(" ", 0, room + 1)
    return text[:space] if space > 0 else text[:room]


def _first_line(message: str, *, strip_error_class: bool) -> str:
    first = message.split("\n", 1)[0].strip()
    if strip_error_class:
        first = _SQLSTATE.sub("", _ERROR_CLASS_PREFIX.sub("", first))
    return first


def message_pattern(text: str, limit: int = MESSAGE_CHARS) -> tuple[str, str | None]:
    """A regex for ``text`` with its variable parts generalised, and an extract rule.

    Only the first ``limit`` characters or so are used, cut at a word. The
    extract rule captures the first quoted value as ``value``.
    """
    out: list[str] = []
    extract: str | None = None
    used = pos = 0
    for m in _VARIABLE.finditer(text):
        literal = text[pos : m.start()]
        if used + len(literal) >= limit:
            out.append(_escape(_cut(literal, limit - used)))
            break
        out.append(_escape(literal))
        kind = m.lastgroup or "word"
        if kind in _QUOTED and extract is None:
            before = _escape(" ".join(literal.split()[-3:]))
            extract = (before + " " if before else "") + _QUOTED[kind]
        out.append(_GENERIC[kind])
        used += len(literal) + len(m.group())
        pos = m.end()
        if used >= limit:
            break
    else:
        out.append(_escape(_cut(text[pos:], max(limit - used, 0))))
    pattern = "".join(out).strip()
    while r"\S+\S+" in pattern:
        pattern = pattern.replace(r"\S+\S+", r"\S+")
    if extract and not re.search(extract, text):
        extract = None
    if not pattern or not re.search(pattern, text):
        pattern = _escape(_cut(text, limit))
    return pattern, extract


def guess_category(*texts: str) -> str:
    """The category whose hint fits the first text that fits any hint, else "code"."""
    for words in texts:
        for category, hint in _CATEGORY_HINTS:
            if re.search(hint, words):
                return category
    return "code"


def _headline(record: ExceptionRecord) -> str:
    first = record.message.split("\n", 1)[0]
    return f"{record.type}: {first}"


def next_id(catalog: Catalog, prefix: str = DEFAULT_PREFIX) -> str:
    taken = {e.id for e in catalog}
    n = 1
    while f"{prefix}-{n:03d}" in taken:
        n += 1
    return f"{prefix}-{n:03d}"


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _example(analysis: Analysis, redactor: Redactor) -> list[str]:
    root = analysis.root_cause
    assert root is not None
    lines = root_cause_lines(analysis, EXAMPLE_FRAMES) or [root.line]
    out = []
    for line in lines[:EXAMPLE_LINES]:
        text = line.text.rstrip()
        stripped = text.lstrip("\t")
        text = "    " * (len(text) - len(stripped)) + stripped
        out.append(redactor.redact(text).text)
    while out and not out[-1].strip():
        out.pop()
    return out


def _render(
    entry_id: str, category: str, guessed: bool, match: list[tuple[str, str]], extract: str | None,
    example: list[str], source: str,
) -> str:
    out = [
        f"# Drafted by spark-explain from {source}.",
        "# Write the TODO parts, check the match rules, then run:",
        "#   spark-explain catalog check --catalog <this folder>",
        f"id: {entry_id}",
        "title: 'TODO: a short name for this failure'",
        f"category: {category}" + (f"  # a guess; one of: {', '.join(CATEGORIES)}" if guessed else ""),
        "match:",
    ]
    out += [f"  {key}: {_quote(value)}" for key, value in match]
    if extract:
        out += ["extract:", f"  - {_quote(extract)}"]
    value = " It was {value|named in the error}." if extract else ""
    out += [
        "explanation: >",
        f"  TODO: what happened, in plain words, and why Spark failed.{value}",
        "causes:",
        "  - 'TODO: the most common reason this happens.'",
        "fixes:",
        "  - 'TODO: the first thing to try.'",
        "  - 'TODO: what to do if that does not help.'",
        "# docs:",
        "#   - https://spark.apache.org/docs/latest/",
    ]
    if example:
        indicator = "|2" if example[0][:1].isspace() else "|"
        out.append(f"example: {indicator}")
        out += [f"  {line}" if line else "" for line in example]
    return "\n".join(out) + "\n"


def draft_entry(
    analysis: Analysis,
    catalog: Catalog,
    explained_by: Entry | None = None,
    *,
    entry_id: str | None = None,
    category: str | None = None,
    redactor: Redactor | None = None,
) -> Draft:
    """Draft an entry for the analysis's root cause and check it explains its own example."""
    root = analysis.root_cause
    if root is None:
        raise DraftError("no failure found, so there is nothing to draft an entry for")
    redactor = redactor or Redactor()
    record = root.record
    match: list[tuple[str, str]] = []
    extract = None
    if record is None:  # a signal, such as a container killed by YARN
        text = redactor.redact(root.line.text).text
        pattern, extract = message_pattern(text)
        match.append(("text", pattern))
        hints: tuple[str, ...] = (text,)
    else:
        chain = root.top.chain() if root.top is not None else [record]
        hints = (_headline(record), " ".join(_headline(m) for m in chain))
        if record.error_class:
            match.append(("error_class", record.error_class.split(".", 1)[0]))
        else:
            python_side = record.language == "python" or record.type.startswith("pyspark.")
            match.append(("exception", record.short_type if python_side else record.type))
        first = redactor.redact(_first_line(record.message, strip_error_class=bool(record.error_class))).text
        if first:
            pattern, extract = message_pattern(first)
            if not record.error_class:
                match.append(("message", pattern))
    guessed = category is None
    category = category or guess_category(*hints)
    if category not in CATEGORIES:
        raise DraftError(f"category {category!r} must be one of: {', '.join(CATEGORIES)}")
    entry_id = entry_id or next_id(catalog)
    text = _render(entry_id, category, guessed, match, extract, _example(analysis, redactor),
                   ", ".join(analysis.sources) or "standard input")
    entry = parse_entry(yaml.safe_load(text), f"draft {entry_id}")
    others = [e for e in catalog if e.id != entry_id]
    check = check_entry(entry, Catalog([*others, entry]))
    return Draft(entry_id, text, entry, check, explained_by)
