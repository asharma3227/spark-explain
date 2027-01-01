"""Every built-in entry must explain its own example log."""

import pytest

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import parse_lines
from spark_explain.matcher import explain

CATALOG = load_catalog()


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.id)
def test_example_is_explained_by_its_entry(entry):
    assert entry.example, f"{entry.id} needs an example log"
    analysis = analyze([parse_lines(entry.id, entry.example.splitlines())])
    assert analysis.root_cause is not None, "no failure found in the example"
    best = explain(analysis, CATALOG, limit=1)[0].best
    assert best is not None, f"root cause {analysis.root_cause.title!r} matched no entry"
    assert best.entry.id == entry.id
    rendered = " ".join([best.explanation, *best.causes, *best.fixes])
    unfilled = [name for name in entry.placeholders if f"<{name}>" in rendered]
    assert not unfilled, f"the example does not provide {unfilled}"


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.id)
def test_entries_are_complete(entry):
    assert entry.docs, "link at least one page of documentation"
    assert len(entry.fixes) >= 2
    assert entry.origin.endswith(f"{entry.id}.yaml"), "name the file after the id"
