import re

import pytest
import yaml

from spark_explain.analysis import analyze
from spark_explain.catalog import Catalog, load_catalog, parse_entry
from spark_explain.cli import main
from spark_explain.draft import draft_entry, guess_category, message_pattern, next_id
from spark_explain.ingest import parse_lines

ICEBERG = """\
24/03/02 04:10:11 INFO SparkContext: Running Spark version 3.5.1
24/03/02 04:12:40 ERROR AppendDataExec: Data source write support IcebergBatchWrite(table=lake.events) is aborting.
24/03/02 04:12:40 ERROR Utils: Aborting task
org.apache.iceberg.exceptions.CommitFailedException: Cannot commit lake.events because base metadata location 's3://acme-lake/events/metadata/00012-3f1c.metadata.json' is not same as the current table metadata location 's3://acme-lake/events/metadata/00013-9a2e.metadata.json' for user ops@example.com on 10.2.3.4
\tat org.apache.iceberg.aws.glue.GlueTableOperations.checkMetadataLocation(GlueTableOperations.java:272)
\tat org.apache.iceberg.aws.glue.GlueTableOperations.doCommit(GlueTableOperations.java:146)
\tat org.apache.iceberg.BaseMetastoreTableOperations.commit(BaseMetastoreTableOperations.java:135)
\tat org.apache.iceberg.SnapshotProducer.lambda$commit$2(SnapshotProducer.java:400)
\tat org.apache.iceberg.util.Tasks$Builder.runTaskWithRetry(Tasks.java:413)
"""


def analysis_of(text, name="job.log"):
    return analyze([parse_lines(name, text.splitlines())])


def test_message_pattern_generalises_what_changes_between_runs():
    text = "Cannot commit lake.events because base metadata location 's3://a/m/00012.json' is not 42 times"
    pattern, extract = message_pattern(text)
    assert re.search(pattern, text)
    assert re.search(pattern, text.replace("00012", "00099").replace("42", "7"))
    assert "\\ " not in pattern and "00012" not in pattern
    assert extract == "base metadata location '(?P<value>[^']+)'"
    assert re.search(extract, text).group("value") == "s3://a/m/00012.json"


@pytest.mark.parametrize(
    ("text", "same"),
    [
        ("Failed to connect to ip-10-0-1-7/10.0.1.7:7337", "Failed to connect to host-b/10.9.9.9:7000"),
        ("Path does not exist: hdfs://nn:8020/data/2024/01/15", "Path does not exist: hdfs://nn:8020/data/x"),
        ("File /tmp/spark-1a2b/shuffle_3_7_0.data (No such file)", "File /mnt/x/y.data (No such file)"),
        ("column `amount` of table `sales`.`orders`", "column `amt` of table `a`.`b`"),
        ('Unrecognized token "nan" at line 12', 'Unrecognized token "inf" at line 3'),
        ("Executor lost: <ip> executor 3", "Executor lost: 10.1.1.1 executor 12"),
    ],
)
def test_generalised_pattern_matches_other_runs(text, same):
    pattern, _ = message_pattern(text)
    assert re.search(pattern, text), pattern
    assert re.search(pattern, same), pattern


def test_long_message_is_cut_at_a_word():
    text = "word " * 60
    pattern, _ = message_pattern(text.strip())
    assert len(pattern) <= 100 and not pattern.endswith(" ")
    assert pattern.endswith("word")


def test_special_characters_are_escaped():
    text = "invalid literal for int() with base 10: 'n/a' [x] a+b? $1 {y} a|b ^c"
    pattern, _ = message_pattern(text)
    assert re.search(pattern, text)
    assert re.search(pattern, text.replace("'n/a'", "'abc'"))


@pytest.mark.parametrize(
    ("texts", "category"),
    [
        (("java.lang.OutOfMemoryError: Java heap space",), "memory"),
        (("org.apache.spark.shuffle.FetchFailedException: x",), "shuffle"),
        (("AnalysisException: [UNRESOLVED_COLUMN] x amt#403",), "schema"),
        (("java.nio.file.AccessDeniedException: s3a://b/x: 403 Forbidden",), "permissions"),
        (("java.io.IOException: No space left on device",), "storage"),
        (("ValueError: bad", "PythonException: An exception was thrown from the Python worker"), "python"),
        (("ValueError: bad",), "code"),
    ],
)
def test_category_guesses(texts, category):
    assert guess_category(*texts) == category


def test_next_id_skips_ids_in_use():
    base = {"title": "t", "category": "code", "match": {"text": "x"}, "explanation": "e", "fixes": ["f"]}
    catalog = Catalog([parse_entry({**base, "id": i}, i) for i in ("SPK-TEAM-001", "SPK-TEAM-002")])
    assert next_id(catalog) == "SPK-TEAM-003"
    assert next_id(Catalog([])) == "SPK-TEAM-001"


def test_draft_of_an_unknown_failure_is_valid_and_explains_itself():
    catalog = load_catalog()
    draft = draft_entry(analysis_of(ICEBERG), catalog)
    data = yaml.safe_load(draft.text)
    assert data["id"] == "SPK-TEAM-001"
    assert data["match"]["exception"] == "org.apache.iceberg.exceptions.CommitFailedException"
    assert data["match"]["message"] == "Cannot commit lake\\.events because base metadata location '[^']+'"
    assert data["category"] == "storage"  # from the s3:// paths
    assert draft.check.outcome == "ok", draft.check.problem
    assert draft.already is None
    # the example is the failing block, frames cut to three, redacted
    example = data["example"].splitlines()
    assert example[0].startswith("org.apache.iceberg.exceptions.CommitFailedException: Cannot commit")
    assert sum(line.lstrip().startswith("at ") for line in example) == 3
    assert "ops@example.com" not in draft.text and "10.2.3.4" not in draft.text
    assert "<email>" in data["example"]


def test_draft_uses_the_error_class_when_there_is_one(fixture_path):
    from spark_explain.ingest import read_inputs

    analysis = analyze(read_inputs([fixture_path("databricks_analysis.txt")]))
    draft = draft_entry(analysis, load_catalog(), entry_id="SPK-SQL-901", category="schema")
    data = yaml.safe_load(draft.text)
    assert data["match"] == {"error_class": "UNRESOLVED_COLUMN"}
    assert data["extract"] == ["parameter with name `(?P<value>[^`]+)`"]
    assert "{value|" in data["explanation"]
    assert "# a guess" not in draft.text


def test_example_starting_with_indentation_still_loads():
    text = "Traceback (most recent call last):\n  File \"/a.py\", line 1, in <module>\n    f()\nValueError: no"
    draft = draft_entry(analysis_of(text), load_catalog())
    assert draft.text.count("example: |2") == 0  # the traceback starts unindented
    lines = "   " + ICEBERG.splitlines()[3]
    indented = draft_entry(analysis_of(lines), load_catalog())
    assert "example: |2" in indented.text
    assert yaml.safe_load(indented.text)["example"].startswith(" ")


def test_catalog_new_then_check_then_explain(tmp_path, capsys):
    log = tmp_path / "job.log"
    log.write_text(ICEBERG)
    folder = tmp_path / "team"
    folder.mkdir()
    assert main(["catalog", "new", str(log), "-o", str(folder)]) == 0
    err = capsys.readouterr().err
    assert f"wrote {folder / 'SPK-TEAM-001.yaml'}" in err
    assert "the draft explains its own example" in err

    assert main(["catalog", "check", "--catalog", str(folder), "--extra-only"]) == 0
    assert "ok    SPK-TEAM-001" in capsys.readouterr().out

    assert main(["--catalog", str(folder), str(log)]) == 0
    assert "KNOWN ISSUE  SPK-TEAM-001  TODO: a short name for this failure" in capsys.readouterr().out

    # the next draft for this folder takes the next id, and never overwrites
    assert main(["catalog", "new", str(log), "-o", str(folder), "--catalog", str(folder)]) == 0
    assert (folder / "SPK-TEAM-002.yaml").exists()
    capsys.readouterr()
    assert main(["catalog", "new", str(log), "-o", str(folder / "SPK-TEAM-001.yaml")]) == 1
    assert "already exists" in capsys.readouterr().err


def test_catalog_new_reports_an_entry_that_already_explains_it(fixture_path, capsys):
    assert main(["catalog", "new", fixture_path("executor_oom.log")]) == 0
    captured = capsys.readouterr()
    assert "note: SPK-MEM-001 (Out of Java heap memory) already explains this failure" in captured.err
    assert "warning: example is explained by SPK-MEM-001 instead" in captured.err
    assert captured.out.startswith("# Drafted by spark-explain")


def test_catalog_new_errors(fixture_path, capsys):
    assert main(["catalog", "new", fixture_path("clean_run.log")]) == 2
    assert "nothing to draft" in capsys.readouterr().err
    assert main(["catalog", "new", "--id", "TEAM-1", fixture_path("executor_oom.log")]) == 1
    assert "must look like SPK-TEAM-001" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        main(["catalog", "new", "--category", "weather", fixture_path("executor_oom.log")])
    assert exc.value.code == 1
