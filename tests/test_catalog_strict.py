import pytest
import yaml

from spark_explain.catalog import load_catalog, parse_entry
from spark_explain.cli import main
from spark_explain.selftest import lint_entry

GOOD = """\
id: SPK-OUR-001
title: Our warehouse quota is used up
category: storage
match:
  exception: java.io.IOException
  message: 'Quota exceeded for warehouse'
extract:
  - 'Quota exceeded for warehouse (?P<warehouse>\\w+)'
explanation: The quota of warehouse {warehouse|the warehouse} is used up.
fixes: [Ask the platform team for more quota., Delete old snapshots.]
docs: [https://docs.example.com/quota]
example: |
  java.io.IOException: Quota exceeded for warehouse acme
  	at com.acme.fs.Quota.check(Quota.java:10)
"""


def entry(text=GOOD, **changes):
    data = yaml.safe_load(text)
    data.update(changes)
    return parse_entry(data, "our.yaml")


def test_a_well_written_entry_passes():
    assert lint_entry(entry()) == []


def test_every_built_in_entry_passes():
    assert {e.id: lint_entry(e) for e in load_catalog() if lint_entry(e)} == {}


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"title": "TODO: a short name for this failure"}, "TODO text left in the entry"),
        ({"fixes": ["TODO: the first thing to try.", "Delete old snapshots."]}, "TODO text left in the entry"),
        ({"title": "Our quota is used up."}, "title ends with a full stop"),
        ({"title": "x" * 73}, "title is longer than 72 characters"),
        ({"explanation": "The quota is used up."}, "extracted but never used: warehouse"),
        ({"fixes": ["Delete old snapshots.", "Delete old snapshots."]}, "a fix is listed twice"),
        ({"fixes": ["Delete old snapshots."]}, "give at least two fixes, in the order to try them"),
        ({"docs": ["http://docs.example.com/quota"]}, "docs links must be https: http://docs.example.com/quota"),
        ({"docs": []}, "no docs link backs the fixes"),
        ({"example": None}, "no example"),
        (
            {"example": "java.io.IOException: Quota exceeded for warehouse acme, owner ana.silva@acme.com\n"},
            "example may contain private data: email",
        ),
        (
            {"example": "java.io.IOException: Quota exceeded for warehouse acme\n"
                        "  spark.hadoop.fs.s3a.secret.key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n"},
            "example may contain private data: secret_setting",
        ),
    ],
)
def test_problems_a_reviewer_would_raise(changes, problem):
    assert problem in lint_entry(entry(**changes))


def test_made_up_addresses_in_examples_are_fine():
    example = "24/01/15 ERROR Executor: on 10.0.3.17 (ip-10-0-3-17.ec2.internal)\n" + yaml.safe_load(GOOD)["example"]
    assert lint_entry(entry(example=example)) == []


def test_strict_check_from_the_command_line(tmp_path, capsys):
    (tmp_path / "our.yaml").write_text(GOOD)
    assert main(["catalog", "check", "--catalog", str(tmp_path), "--extra-only", "--strict"]) == 0
    capsys.readouterr()
    (tmp_path / "our.yaml").write_text(GOOD.replace("docs: [https://docs.example.com/quota]\n", ""))
    assert main(["catalog", "check", "--catalog", str(tmp_path), "--extra-only"]) == 0
    capsys.readouterr()
    assert main(["catalog", "check", "--catalog", str(tmp_path), "--extra-only", "--strict"]) == 1
    out = capsys.readouterr().out
    assert "fail  SPK-OUR-001  Our warehouse quota is used up  no docs link backs the fixes" in out
