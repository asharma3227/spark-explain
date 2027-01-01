"""The catalog of known Spark failures.

Each entry is one YAML file. The built-in entries live in ``entries/`` next
to this module; teams can add their own folders with ``--catalog DIR``.

.. code-block:: yaml

    id: SPK-MEM-001                 # SPK-<AREA>-<3 digits>, unique
    title: Out of Java heap memory
    category: memory                # one of CATEGORIES
    match:                          # every key given must match (AND);
      exception: java.lang.OutOfMemoryError   # items in a list are alternatives (OR)
      message: 'Java heap space'    # regex, searched in the exception message
      # error_class: UNRESOLVED_COLUMN   (exact, or a parent of the error class)
      # text: 'regex'                    (searched in every line of the log)
    extract:                        # optional; named groups fill {placeholders}
      - 'of (?P<limit>[\\d.]+ ?[KMGT]?B) physical'
    explanation: >
      What happened, in plain words. The limit was {limit|the container limit}.
      # {name|fallback} uses the fallback text when the log lacks the value
    causes: [...]                   # optional
    fixes: [...]                    # required, most useful first
    docs: [https://...]             # optional
    example: |                      # optional; a log excerpt this entry must explain
      ...
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Iterator

import yaml

if TYPE_CHECKING:  # importlib.resources.abc is new in Python 3.11
    from importlib.resources.abc import Traversable

CATEGORIES = (
    "memory",
    "shuffle",
    "serialization",
    "schema",
    "data",
    "dependency",
    "storage",
    "permissions",
    "python",
    "streaming",
    "cluster",
    "performance",
    "code",
)
MATCH_KEYS = ("error_class", "exception", "message", "text")
REQUIRED_KEYS = ("id", "title", "category", "match", "explanation", "fixes")
OPTIONAL_KEYS = ("extract", "causes", "docs", "example")

ID_PATTERN = re.compile(r"^SPK-[A-Z]+-\d{3}$")
# {name} or {name|text to use when the log does not contain the value}
PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)(?:\|([^{}]*))?\}")
_ERROR_CLASS_VALUE = re.compile(r"^[A-Z_][A-Z0-9_]*(?:\.[A-Z_][A-Z0-9_]*)*$")


class CatalogError(Exception):
    """A catalog file that cannot be used, with the file and the reason."""


@dataclass(frozen=True)
class Match:
    error_class: tuple[str, ...] = ()
    exception: tuple[str, ...] = ()
    message: tuple[re.Pattern[str], ...] = ()
    text: tuple[re.Pattern[str], ...] = ()

    @property
    def specificity(self) -> int:
        """How precise the rule is; used to prefer one entry over another."""
        return (
            4 * bool(self.error_class)
            + 2 * bool(self.exception)
            + bool(self.message)
            + bool(self.text)
        )


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    category: str
    match: Match
    explanation: str
    fixes: tuple[str, ...]
    causes: tuple[str, ...] = ()
    docs: tuple[str, ...] = ()
    extract: tuple[re.Pattern[str], ...] = ()
    example: str | None = None
    origin: str = ""

    @property
    def placeholders(self) -> set[str]:
        names: set[str] = set()
        for text in (self.explanation, *self.causes, *self.fixes):
            names.update(m.group(1) for m in PLACEHOLDER.finditer(text))
        return names


@dataclass
class Catalog:
    entries: list[Entry]

    def __post_init__(self) -> None:
        self.by_id = {entry.id: entry for entry in self.entries}

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self) -> Iterator[Entry]:
        return iter(self.entries)

    def get(self, entry_id: str) -> Entry | None:
        return self.by_id.get(entry_id)


def _strings(value: Any, where: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise CatalogError(f"{where} must be a string or a list of non-empty strings")
    if not value and not allow_empty:
        raise CatalogError(f"{where} must not be empty")
    return tuple(v.strip() for v in value)


def _regexes(value: Any, where: str) -> tuple[re.Pattern[str], ...]:
    compiled = []
    for pattern in _strings(value, where):
        try:
            compiled.append(re.compile(pattern))
        except re.error as exc:
            raise CatalogError(f"{where}: invalid regex {pattern!r}: {exc}") from None
    return tuple(compiled)


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CatalogError(f"{where} must be non-empty text")
    return " ".join(value.split())


def parse_entry(data: Any, origin: str) -> Entry:
    """Validate one catalog entry and compile its patterns."""

    def fail(reason: str) -> CatalogError:
        return CatalogError(f"{origin}: {reason}")

    if not isinstance(data, dict):
        raise fail("a catalog entry must be a mapping")
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        raise fail("missing " + ", ".join(missing))
    unknown = sorted(set(data) - set(REQUIRED_KEYS) - set(OPTIONAL_KEYS))
    if unknown:
        raise fail("unknown key " + ", ".join(unknown))

    entry_id = data["id"]
    if not isinstance(entry_id, str) or not ID_PATTERN.match(entry_id):
        raise fail(f"id {entry_id!r} must look like SPK-MEM-001")
    if data["category"] not in CATEGORIES:
        raise fail(f"category {data['category']!r} must be one of: {', '.join(CATEGORIES)}")

    raw_match = data["match"]
    if not isinstance(raw_match, dict) or not raw_match:
        raise fail("match must be a mapping with at least one of: " + ", ".join(MATCH_KEYS))
    bad = sorted(set(raw_match) - set(MATCH_KEYS))
    if bad:
        raise fail("unknown match key " + ", ".join(bad))
    try:
        error_classes = _strings(raw_match.get("error_class", []), "match.error_class", allow_empty=True)
        for value in error_classes:
            if not _ERROR_CLASS_VALUE.match(value):
                raise CatalogError(f"match.error_class {value!r} must look like UNRESOLVED_COLUMN")
        match = Match(
            error_class=error_classes,
            exception=_strings(raw_match.get("exception", []), "match.exception", allow_empty=True),
            message=_regexes(raw_match["message"], "match.message") if "message" in raw_match else (),
            text=_regexes(raw_match["text"], "match.text") if "text" in raw_match else (),
        )
        extract = _regexes(data["extract"], "extract") if "extract" in data else ()
        entry = Entry(
            id=entry_id,
            title=_text(data["title"], "title"),
            category=data["category"],
            match=match,
            explanation=_text(data["explanation"], "explanation"),
            fixes=tuple(_text(f, "fixes") for f in _strings(data["fixes"], "fixes")),
            causes=tuple(_text(c, "causes") for c in _strings(data.get("causes", []), "causes", allow_empty=True)),
            docs=_strings(data.get("docs", []), "docs", allow_empty=True),
            extract=extract,
            example=data.get("example"),
            origin=origin,
        )
    except CatalogError as exc:
        raise fail(str(exc)) from None

    if entry.example is not None and (not isinstance(entry.example, str) or not entry.example.strip()):
        raise fail("example must be a non-empty block of log text")
    for url in entry.docs:
        if not url.startswith(("https://", "http://")):
            raise fail(f"docs link {url!r} must be a URL")
    groups = {name for pattern in entry.extract for name in pattern.groupindex}
    for pattern in entry.extract:
        if not pattern.groupindex:
            raise fail(f"extract pattern {pattern.pattern!r} has no named group")
    undefined = sorted(entry.placeholders - groups)
    if undefined:
        raise fail("placeholder " + ", ".join("{" + n + "}" for n in undefined) + " is not captured by extract")
    return entry


def _yaml_files(folder: Traversable) -> list[Traversable]:
    return sorted(
        (f for f in folder.iterdir() if f.is_file() and f.name.endswith((".yaml", ".yml"))),
        key=lambda f: f.name,
    )


def load_folder(folder: Traversable | Path | str) -> list[Entry]:
    """Load every ``*.yaml`` file in ``folder``. Ids must be unique within it."""
    if isinstance(folder, str):
        folder = Path(folder)
    if not folder.is_dir():
        raise CatalogError(f"{folder}: not a folder")
    entries: list[Entry] = []
    seen: dict[str, str] = {}
    for file in _yaml_files(folder):
        origin = str(file)
        try:
            data = yaml.safe_load(file.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise CatalogError(f"{origin}: not valid YAML: {exc}") from None
        entry = parse_entry(data, origin)
        if entry.id in seen:
            raise CatalogError(f"{origin}: id {entry.id} is already used by {seen[entry.id]}")
        seen[entry.id] = origin
        entries.append(entry)
    return entries


def builtin_folder() -> Traversable:
    return resources.files(__name__) / "entries"


def load_catalog(extra: Iterable[str | Path] = (), *, builtin: bool = True) -> Catalog:
    """The built-in entries plus any extra folders.

    An entry in an extra folder replaces a built-in entry with the same id,
    so a team can adjust the advice for its own platform.
    """
    by_id: dict[str, Entry] = {}
    if builtin:
        for entry in load_folder(builtin_folder()):
            by_id[entry.id] = entry
    for folder in extra:
        for entry in load_folder(folder):
            by_id[entry.id] = entry
    return Catalog(sorted(by_id.values(), key=lambda e: e.id))
