"""``catalog list`` and ``catalog show``: read the catalog without opening its YAML files."""

from __future__ import annotations

import difflib
import json
import textwrap
from pathlib import Path
from typing import Any

from .catalog import Catalog, Entry, Match, builtin_folder
from .matcher import MatchResult

WIDTH = 88


def is_builtin(entry: Entry) -> bool:
    return entry.origin.startswith(str(builtin_folder()))


def source(entry: Entry) -> str:
    return "built-in" if is_builtin(entry) else entry.origin


def find_entries(catalog: Catalog, words: list[str] = (), category: str | None = None) -> list[Entry]:
    """Entries in ``category`` whose id, title, explanation, causes or fixes contain every word."""
    wanted = [w.lower() for w in words]
    found = []
    for entry in catalog:
        if category and entry.category != category:
            continue
        text = " ".join((entry.id, entry.title, entry.explanation, *entry.causes, *entry.fixes)).lower()
        if all(w in text for w in wanted):
            found.append(entry)
    return found


def close_ids(catalog: Catalog, entry_id: str) -> list[str]:
    return difflib.get_close_matches(entry_id, [e.id for e in catalog], n=3, cutoff=0.6)


def render_list(entries: list[Entry], total: int) -> str:
    if not entries:
        return "No entries match.\n"
    id_width = max(len(e.id) for e in entries)
    category_width = max(len("CATEGORY"), *(len(e.category) for e in entries))
    lines = [f"{'ID':<{id_width}}  {'CATEGORY':<{category_width}}  TITLE"]
    for e in entries:
        own = "" if is_builtin(e) else f"  ({e.origin})"
        lines.append(f"{e.id:<{id_width}}  {e.category:<{category_width}}  {e.title}{own}")
    shown = len(entries)
    lines.append("")
    lines.append(f"{shown} entries" if shown == total else f"{shown} of {total} entries")
    return "\n".join(lines) + "\n"


def render_list_json(entries: list[Entry]) -> str:
    rows = [{"id": e.id, "title": e.title, "category": e.category, "source": source(e)} for e in entries]
    return json.dumps(rows, indent=2) + "\n"


def describe_match(match: Match) -> list[str]:
    """The match rules in words, one rule per line; every line must hold."""

    def either(values) -> str:
        return " or ".join(values)

    rules = []
    if match.error_class:
        rules.append(f"error class {either(match.error_class)}")
    if match.exception:
        rules.append(f"exception {either(match.exception)}")
    if match.message:
        rules.append(f"message matches {either(f'/{p.pattern}/' for p in match.message)}")
    if match.text:
        rules.append(f"log contains {either(f'/{p.pattern}/' for p in match.text)}")
    return [rule if i == 0 else f"and {rule}" for i, rule in enumerate(rules)]


def _paragraph(text: str, indent: str = "  ") -> list[str]:
    return textwrap.wrap(" ".join(text.split()), WIDTH, initial_indent=indent, subsequent_indent=indent)


def _item(marker: str, text: str) -> list[str]:
    pad = " " * (len(marker) + 2)
    return textwrap.wrap(" ".join(text.split()), WIDTH, initial_indent=f"  {marker}", subsequent_indent=pad)


def extracted_names(entry: Entry) -> list[str]:
    names: list[str] = []
    for pattern in entry.extract:
        names.extend(n for n in pattern.groupindex if n not in names)
    return names


def render_entry(entry: Entry) -> str:
    """One entry as a catalog author would want to read it, placeholders and all."""
    out = [f"{entry.id}  {entry.title}", f"category: {entry.category}   source: {source(entry)}", ""]
    out.append("Matches when")
    out.extend(f"  {rule}" for rule in describe_match(entry.match))
    names = extracted_names(entry)
    if names:
        out.append(f"  and pulls out: {', '.join(names)}")
    out += ["", "Explanation", *_paragraph(entry.explanation)]
    if entry.causes:
        out += ["", "Likely causes"]
        for cause in entry.causes:
            out += _item("- ", cause)
    out += ["", "Fixes"]
    for n, fix in enumerate(entry.fixes, 1):
        out += _item(f"{n}. ", fix)
    if entry.docs:
        out += ["", "Docs", *(f"  {url}" for url in entry.docs)]
    if entry.example:
        out += ["", "Example"]
        out += [f"  {line.expandtabs(4)}".rstrip() for line in entry.example.rstrip("\n").splitlines()]
    return "\n".join(out) + "\n"


def entry_dict(entry: Entry) -> dict[str, Any]:
    m = entry.match
    return {
        "id": entry.id,
        "title": entry.title,
        "category": entry.category,
        "source": source(entry),
        "match": {
            "error_class": list(m.error_class),
            "exception": list(m.exception),
            "message": [p.pattern for p in m.message],
            "text": [p.pattern for p in m.text],
        },
        "extract": [p.pattern for p in entry.extract],
        "explanation": " ".join(entry.explanation.split()),
        "causes": list(entry.causes),
        "fixes": list(entry.fixes),
        "docs": list(entry.docs),
        "example": entry.example,
    }


def render_entry_json(entry: Entry) -> str:
    return json.dumps(entry_dict(entry), indent=2) + "\n"


def entry_yaml(entry: Entry) -> str:
    """The entry's file as it was written, to copy as a starting point for a new one."""
    if is_builtin(entry):
        return (builtin_folder() / Path(entry.origin).name).read_text(encoding="utf-8")
    return Path(entry.origin).read_text(encoding="utf-8")


# The reference page: every entry, grouped by category, for reading on GitHub.

REFERENCE_PATH = "docs/catalog.md"


def _code(text: str) -> str:
    """A Markdown code span that survives backticks inside ``text``."""
    longest = max((len(run) for run in _backtick_runs(text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _backtick_runs(text: str) -> list[str]:
    runs, current = [], ""
    for ch in text:
        if ch == "`":
            current += ch
        elif current:
            runs.append(current)
            current = ""
    if current:
        runs.append(current)
    return runs


def _md(text: str) -> str:
    """Prose with Markdown's active characters escaped; code spans are left alone."""
    parts = text.split("`")
    for i in range(0, len(parts), 2):  # outside code spans
        parts[i] = (
            parts[i].replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_").replace("<", "&lt;")
        )
    return "`".join(parts)


def _filled(entry: Entry, text: str) -> str:
    """Placeholders as a reader sees them without a log: the fallback text, or <name>."""
    return " ".join(MatchResult(entry, None, None, 0).render(text).split())  # type: ignore[arg-type]


def _anchor(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    slug = "".join(ch for ch in heading.lower() if ch.isalnum() or ch in " -_")
    return slug.replace(" ", "-")


def _match_md(match: Match) -> str:
    parts = []
    if match.error_class:
        parts.append("error class " + " or ".join(_code(c) for c in match.error_class))
    if match.exception:
        parts.append("exception " + " or ".join(_code(e) for e in match.exception))
    if match.message:
        parts.append("message matches " + " or ".join(_code(p.pattern) for p in match.message))
    if match.text:
        parts.append("log contains " + " or ".join(_code(p.pattern) for p in match.text))
    return ", and ".join(parts)


def render_reference(catalog: Catalog, categories: tuple[str, ...]) -> str:
    """Markdown for every entry, grouped by category in ``categories`` order."""
    by_category: dict[str, list[Entry]] = {c: [] for c in categories}
    for entry in catalog:
        by_category.setdefault(entry.category, []).append(entry)
    used = [c for c, entries in by_category.items() if entries]

    def heading(entry: Entry) -> str:
        return f"{entry.id}: {entry.title}"

    out = [
        "# Catalog reference",
        "",
        f"All {len(catalog)} entries of the built-in catalog, grouped by category. This page is generated",
        "from `src/spark_explain/catalog/entries/` by `spark-explain catalog docs -o docs/catalog.md`;",
        "edit the entries, not this page. Text in the form `<name>` is filled from the log.",
        "",
        "| Category | Entries |",
        "| --- | --- |",
    ]
    for category in used:
        links = ", ".join(f"[{e.id}](#{_anchor(heading(e))})" for e in by_category[category])
        out.append(f"| {category} | {links} |")
    for category in used:
        out += ["", f"## {category.capitalize()}"]
        for entry in by_category[category]:
            out += ["", f"### {_md(heading(entry))}", ""]
            out.append(f"Matches when: {_match_md(entry.match)}.")
            out += ["", _md(_filled(entry, entry.explanation))]
            if entry.causes:
                out += ["", "**Likely causes**", ""]
                out += [f"- {_md(_filled(entry, c))}" for c in entry.causes]
            out += ["", "**Fixes**", ""]
            out += [f"{n}. {_md(_filled(entry, f))}" for n, f in enumerate(entry.fixes, 1)]
            if entry.docs:
                out += ["", "**Docs:** " + ", ".join(f"<{url}>" for url in entry.docs)]
    return "\n".join(out) + "\n"
