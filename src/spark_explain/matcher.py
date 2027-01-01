"""Match findings against the catalog.

An entry's ``error_class``, ``exception`` and ``message`` rules describe one
exception, so they must all hold for the same member of the finding's chain
(any member: a FetchFailedException entry still applies when the deepest
cause is the IOException under it). For a signal the ``message`` rules are
tried on the signal's line. ``text`` rules are searched in the whole log.

When several entries match, the most specific wins: error class rules count
4, exception rules 2, message and text rules 1 each. Ties go to the entry
that matched the deeper exception, then to the lower id.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .analysis import Analysis, Finding
from .catalog import PLACEHOLDER, Catalog, Entry
from .model import ExceptionRecord


@dataclass
class MatchResult:
    entry: Entry
    finding: Finding
    record: ExceptionRecord | None  # the chain member the rules matched, if any
    depth: int  # position of that member in the chain; signals and text rules use 0
    values: dict[str, str] = field(default_factory=dict)

    @property
    def specificity(self) -> int:
        return self.entry.match.specificity

    def render(self, text: str) -> str:
        """Fill ``{placeholders}`` with the extracted values.

        A value the log did not contain becomes the placeholder's fallback
        text (``{name|fallback}``), or ``<name>`` when it has none.
        """

        def fill(m) -> str:
            name, fallback = m.group(1), m.group(2)
            if name in self.values:
                return self.values[name]
            return fallback.strip() if fallback is not None else f"<{name}>"

        return PLACEHOLDER.sub(fill, text)

    @property
    def explanation(self) -> str:
        return self.render(self.entry.explanation)

    @property
    def causes(self) -> list[str]:
        return [self.render(c) for c in self.entry.causes]

    @property
    def fixes(self) -> list[str]:
        return [self.render(f) for f in self.entry.fixes]


@dataclass
class Explained:
    """A finding and the catalog entries that explain it, best first."""

    finding: Finding
    matches: list[MatchResult]

    @property
    def best(self) -> MatchResult | None:
        return self.matches[0] if self.matches else None


def _type_matches(record: ExceptionRecord, names: tuple[str, ...]) -> bool:
    return any(record.type == n or record.type.endswith("." + n) for n in names)


def _class_matches(record: ExceptionRecord, classes: tuple[str, ...]) -> bool:
    ec = record.error_class
    return ec is not None and any(ec == c or ec.startswith(c + ".") for c in classes)


def _record_matches(entry: Entry, record: ExceptionRecord) -> bool:
    m = entry.match
    if m.error_class and not _class_matches(record, m.error_class):
        return False
    if m.exception and not _type_matches(record, m.exception):
        return False
    if m.message and not any(p.search(record.message) for p in m.message):
        return False
    return True


class Matcher:
    def __init__(self, catalog: Catalog, analysis: Analysis):
        self.catalog = catalog
        self.analysis = analysis
        self._log_text: str | None = None
        self._text_hits: dict[str, bool] = {}

    @property
    def log_text(self) -> str:
        if self._log_text is None:
            self._log_text = "\n".join(line.text for line in self.analysis.lines)
        return self._log_text

    def _text_matches(self, entry: Entry) -> bool:
        if entry.id not in self._text_hits:
            self._text_hits[entry.id] = any(p.search(self.log_text) for p in entry.match.text)
        return self._text_hits[entry.id]

    def _extract(self, entry: Entry, texts: list[str]) -> dict[str, str]:
        values: dict[str, str] = {}
        for pattern in entry.extract:
            for text in [*texts, self.log_text]:
                m = pattern.search(text)
                if m:
                    for name, value in m.groupdict().items():
                        if value is not None:
                            values.setdefault(name, value.strip())
                    break
        return values

    def match_entry(self, entry: Entry, finding: Finding) -> MatchResult | None:
        m = entry.match
        if m.text and not self._text_matches(entry):
            return None
        record_rules = bool(m.error_class or m.exception or m.message)
        if not record_rules:
            return MatchResult(entry, finding, finding.record, 0, self._extract(entry, [finding.message]))

        if finding.signal is not None:
            if m.error_class or m.exception:
                return None
            if not any(p.search(finding.signal.message) for p in m.message):
                return None
            return MatchResult(entry, finding, None, 0, self._extract(entry, [finding.signal.message]))

        chain = finding.chain or ([finding.record] if finding.record else [])
        for depth in range(len(chain) - 1, -1, -1):  # deepest first
            record = chain[depth]
            if _record_matches(entry, record):
                # the matched exception first, then the rest of its chain, then the log
                texts = [record.message] + [r.message for r in reversed(chain) if r is not record]
                return MatchResult(entry, finding, record, depth, self._extract(entry, texts))
        return None

    def explain(self, finding: Finding) -> Explained:
        results = [r for r in (self.match_entry(e, finding) for e in self.catalog) if r is not None]
        results.sort(key=lambda r: (-r.specificity, -r.depth, r.entry.id))
        return Explained(finding, results)


def explain(analysis: Analysis, catalog: Catalog, limit: int = 10) -> list[Explained]:
    """Catalog matches for the top ``limit`` findings, in ranking order."""
    matcher = Matcher(catalog, analysis)
    return [matcher.explain(f) for f in analysis.findings[:limit]]

