import textwrap

import pytest

from spark_explain.catalog import CATEGORIES, CatalogError, load_catalog, load_folder, parse_entry

VALID = {
    "id": "SPK-TST-001",
    "title": "A test entry",
    "category": "memory",
    "match": {"exception": "java.lang.OutOfMemoryError", "message": "Java heap space"},
    "extract": ["used (?P<used>\\d+ GB)"],
    "explanation": "It ran out;\n  used {used}.",
    "fixes": ["Give it more than {used}."],
}


def entry(**changes):
    data = {**VALID, **changes}
    return parse_entry({k: v for k, v in data.items() if v is not None}, "t.yaml")


def test_valid_entry_is_compiled():
    e = entry()
    assert e.id == "SPK-TST-001"
    assert e.match.exception == ("java.lang.OutOfMemoryError",)
    assert e.match.message[0].search("Java heap space")
    assert e.explanation == "It ran out; used {used}."  # folded to one line
    assert e.placeholders == {"used"}
    assert e.match.specificity == 3


def test_placeholders_with_fallback_text_are_still_checked():
    assert entry(explanation="Used {used|some memory}.").placeholders == {"used"}
    with pytest.raises(CatalogError, match="placeholder {spare}"):
        entry(explanation="{spare|x}")


def test_specificity_weights():
    assert entry(match={"error_class": "DIVIDE_BY_ZERO"}).match.specificity == 4
    assert entry(match={"text": "x", "message": "y"}).match.specificity == 2


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"id": "MEM-1"}, "must look like SPK-MEM-001"),
        ({"category": "misc"}, "category 'misc' must be one of"),
        ({"match": {}}, "match must be a mapping"),
        ({"match": {"exceptions": "x"}}, "unknown match key exceptions"),
        ({"match": {"message": "("}}, "invalid regex"),
        ({"match": {"error_class": "unresolved column"}}, "must look like UNRESOLVED_COLUMN"),
        ({"fixes": []}, "fixes must not be empty"),
        ({"fixes": None}, "missing fixes"),
        ({"extract": ["no group"]}, "has no named group"),
        ({"extract": None}, "placeholder {used} is not captured by extract"),
        ({"docs": ["spark.apache.org"]}, "must be a URL"),
        ({"example": "  "}, "example must be a non-empty block"),
        ({"owner": "me"}, "unknown key owner"),
    ],
)
def test_invalid_entries_are_rejected_with_a_reason(changes, reason):
    with pytest.raises(CatalogError) as exc:
        entry(**changes)
    assert str(exc.value).startswith("t.yaml: ")
    assert reason in str(exc.value)


def write(folder, name, text):
    (folder / name).write_text(textwrap.dedent(text), encoding="utf-8")


MINIMAL = """\
id: {id}
title: Custom
category: storage
match:
  text: 'our-bucket-is-full'
explanation: The team bucket is full.
fixes: [Ask the storage team for quota.]
"""


def test_folder_loading_and_duplicate_ids(tmp_path):
    write(tmp_path, "a.yaml", MINIMAL.format(id="SPK-OUR-001"))
    write(tmp_path, "b.yml", MINIMAL.format(id="SPK-OUR-002"))
    write(tmp_path, "notes.txt", "ignored")
    assert [e.id for e in load_folder(tmp_path)] == ["SPK-OUR-001", "SPK-OUR-002"]

    write(tmp_path, "c.yaml", MINIMAL.format(id="SPK-OUR-001"))
    with pytest.raises(CatalogError, match="already used by"):
        load_folder(tmp_path)


def test_bad_yaml_is_reported_with_the_file(tmp_path):
    write(tmp_path, "bad.yaml", "id: [unclosed\n")
    with pytest.raises(CatalogError, match="bad.yaml: not valid YAML"):
        load_folder(tmp_path)


def test_missing_folder(tmp_path):
    with pytest.raises(CatalogError, match="not a folder"):
        load_folder(tmp_path / "nope")


def test_builtin_catalog_loads_and_extra_folders_override(tmp_path):
    builtin = load_catalog()
    assert builtin.get("SPK-MEM-001") is not None
    assert all(e.category in CATEGORIES for e in builtin)

    write(tmp_path, "mem.yaml", MINIMAL.format(id="SPK-MEM-001"))
    write(tmp_path, "own.yaml", MINIMAL.format(id="SPK-OUR-001"))
    merged = load_catalog([tmp_path])
    assert merged.get("SPK-MEM-001").title == "Custom"
    assert merged.get("SPK-OUR-001") is not None
    assert len(merged) == len(builtin) + 1
