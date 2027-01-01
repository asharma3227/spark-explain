from spark_explain.cli import main
from spark_explain.report_markdown import cell, code


def md(capsys, *args):
    code_ = main(["-f", "markdown", *args])
    return code_, capsys.readouterr().out


def test_known_issue(fixture_path, capsys):
    status, out = md(capsys, fixture_path("executor_oom.log"))
    assert status == 0
    assert out.startswith("## spark-explain: Out of Java heap memory\n")
    assert "**Root cause:** `java.lang.OutOfMemoryError: Java heap space`" in out
    assert "via `SparkException` → `OutOfMemoryError`" in out
    assert "### SPK-MEM-001: Out of Java heap memory" in out
    assert "\n1. Open the failed stage in the Spark UI." in out
    assert "(https://spark.apache.org/docs/latest/tuning.html#memory-management-overview)" in out
    assert "| Finding | Where | Known issue |" in out
    assert "<details><summary>Top frames</summary>" in out


def test_error_class_and_backticks_in_titles(fixture_path, capsys):
    _, out = md(capsys, fixture_path("pyspark_unresolved_column.log"))
    assert "error class `UNRESOLVED_COLUMN.WITH_SUGGESTION` (SQLSTATE `42703`)" in out
    # the message contains backticks, so the code span uses double backticks
    assert "**Root cause:** `` pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN" in out


def test_unknown_and_no_failure(fixture_path, capsys):
    _, out = md(capsys, fixture_path("pyspark_udf_error.log"))
    assert out.startswith("## spark-explain: unknown failure")
    assert "[add an entry](https://github.com/asharma3227/spark-explain/blob/main/CONTRIBUTING.md)" in out
    status, out = md(capsys, fixture_path("clean_run.log"))
    assert status == 2 and out.startswith("## spark-explain: no failure found")


def test_helpers():
    assert code("a  b") == "`a b`"
    assert code("name `x`") == "`` name `x` ``"
    assert cell("a | b\nc") == "a \\| b c"
