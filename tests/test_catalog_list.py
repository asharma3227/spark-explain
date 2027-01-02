import json

import yaml

from spark_explain.cli import main

OWN = """\
id: SPK-OUR-001
title: Our warehouse quota is used up
category: storage
match:
  exception: java.io.IOException
  message: 'Quota exceeded for warehouse'
explanation: The team's warehouse quota is used up.
fixes: [Ask the platform team for more quota.]
"""


def test_list_everything(capsys):
    assert main(["catalog", "list"]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].split() == ["ID", "CATEGORY", "TITLE"]
    assert any(line.startswith("SPK-MEM-001  memory") for line in lines)
    total = len([line for line in lines if line.startswith("SPK-")])
    assert lines[-1] == f"{total} entries"


def test_list_by_category_and_words(capsys):
    assert main(["catalog", "list", "--category", "streaming", "checkpoint"]) == 0
    out = capsys.readouterr().out
    assert "SPK-STR-002" in out
    assert "SPK-MEM-001" not in out
    assert "of " in out.splitlines()[-1]


def test_list_with_no_match(capsys):
    assert main(["catalog", "list", "no-such-word-anywhere"]) == 0
    assert capsys.readouterr().out == "No entries match.\n"


def test_list_json_marks_own_entries(tmp_path, capsys):
    (tmp_path / "our.yaml").write_text(OWN)
    assert main(["catalog", "list", "--catalog", str(tmp_path), "-f", "json", "warehouse"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows == [{
        "id": "SPK-OUR-001",
        "title": "Our warehouse quota is used up",
        "category": "storage",
        "source": str(tmp_path / "our.yaml"),
    }]


def test_show_describes_the_match_rules(capsys):
    assert main(["catalog", "show", "spk-dlt-001"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("SPK-DLT-001  Path or table is not a Delta table\ncategory: storage   source: built-in\n")
    assert "  exception AnalysisException or DeltaAnalysisException\n  and message matches /is not a Delta table/" in out
    assert "  and pulls out: path\n" in out
    assert "\nFixes\n  1. " in out
    assert "\nExample\n  Traceback (most recent call last):" in out


def test_show_json_and_yaml(capsys):
    assert main(["catalog", "show", "SPK-SQL-009", "-f", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["match"]["error_class"] == ["DIVIDE_BY_ZERO"]
    assert data["explanation"].startswith("A division in the query had a divisor of 0.")
    assert main(["catalog", "show", "SPK-SQL-009", "-f", "yaml"]) == 0
    assert yaml.safe_load(capsys.readouterr().out)["id"] == "SPK-SQL-009"


def test_show_own_entry_as_yaml(tmp_path, capsys):
    (tmp_path / "our.yaml").write_text(OWN)
    assert main(["catalog", "show", "SPK-OUR-001", "--catalog", str(tmp_path), "-f", "yaml"]) == 0
    assert capsys.readouterr().out == OWN


def test_show_unknown_id_suggests_close_ones(capsys):
    assert main(["catalog", "show", "SPK-MEM-01"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("spark-explain: error: no catalog entry SPK-MEM-01; did you mean SPK-MEM-001")
    assert main(["catalog", "show", "XYZ"]) == 1
    assert "see spark-explain catalog list" in capsys.readouterr().err
