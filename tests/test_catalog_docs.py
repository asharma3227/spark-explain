"""docs/catalog.md is generated from the catalog and must be kept current."""

import re
from pathlib import Path

from spark_explain.catalog import CATEGORIES, load_catalog
from spark_explain.catalog_view import REFERENCE_PATH, _anchor, _code, _md, render_reference
from spark_explain.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_reference_is_current():
    expected = render_reference(load_catalog(), CATEGORIES)
    actual = (ROOT / REFERENCE_PATH).read_text(encoding="utf-8")
    assert actual == expected, f"{REFERENCE_PATH} is out of date: run spark-explain catalog docs -o {REFERENCE_PATH}"


def test_every_entry_has_a_section_and_every_link_a_target():
    text = render_reference(load_catalog(), CATEGORIES)
    headings = re.findall(r"^### (.+)$", text, re.M)
    assert sorted(h.split(":")[0] for h in headings) == [e.id for e in load_catalog()]
    targets = {_anchor(h.replace("\\", "")) for h in headings}
    links = set(re.findall(r"\]\(#([^)]+)\)", text))
    assert links == targets


def test_placeholders_show_their_fallback_or_name():
    text = render_reference(load_catalog(), CATEGORIES)
    section = text.split("### SPK-SQL-010:")[1].split("\n### ")[0]
    assert "too large for its type (a numeric type)." in section
    brd = text.split("### SPK-BRD-001:")[1].split("\n### ")[0]
    assert "gave up after &lt;seconds> seconds" in brd


def test_markdown_escaping():
    assert _md("select * from t_1 where a < b") == "select \\* from t\\_1 where a &lt; b"
    assert _md("set `spark.sql.ansi_enabled` to *false*") == "set `spark.sql.ansi_enabled` to \\*false\\*"
    assert _code("a`b") == "``a`b``"
    assert _code("`quoted`") == "`` `quoted` ``"


def test_docs_command_prints_the_reference(capsys):
    assert main(["catalog", "docs"]) == 0
    assert capsys.readouterr().out.startswith("# Catalog reference\n")
