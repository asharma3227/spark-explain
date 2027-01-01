"""Every built-in entry must explain its own example log."""

import pytest

from spark_explain.catalog import load_catalog
from spark_explain.selftest import OK, check_entry

CATALOG = load_catalog()


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.id)
def test_example_is_explained_by_its_entry(entry):
    result = check_entry(entry, CATALOG)
    assert result.outcome == OK, result.problem


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.id)
def test_entries_are_complete(entry):
    assert entry.example, "built-in entries need an example log"
    assert entry.docs, "link at least one page of documentation"
    assert len(entry.fixes) >= 2
    assert entry.origin.endswith(f"{entry.id}.yaml"), "name the file after the id"
