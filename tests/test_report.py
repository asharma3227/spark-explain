import json

from spark_explain import __version__
from spark_explain.cli import main


def run(capsys, *args):
    code = main(list(args))
    return code, capsys.readouterr().out


def test_text_report_sections(fixture_path, capsys, monkeypatch):
    monkeypatch.chdir(fixture_path(""))  # short paths, so only the prose decides line length
    code, out = run(capsys, "executor_oom.log")
    assert code == 0
    assert out.startswith(f"spark-explain {__version__}: ")
    for heading in ("ROOT CAUSE", "KNOWN ISSUE  SPK-MEM-001", "Likely causes", "What to try", "Read more",
                    "OTHER FINDINGS"):
        assert heading in out
    assert "    1. Open the failed stage in the Spark UI." in out
    assert "via SparkException -> OutOfMemoryError" in out
    assert max(len(line) for line in out.splitlines() if not line.startswith("    https://")) <= 88


def test_error_class_is_shown(fixture_path, capsys):
    _, out = run(capsys, fixture_path("pyspark_unresolved_column.log"))
    assert "error class UNRESOLVED_COLUMN.WITH_SUGGESTION (SQLSTATE 42703)" in out
    assert "KNOWN ISSUE  SPK-SQL-001" in out
    assert "a column, amount, that does not exist" in out.replace("\n  ", " ")


def test_unknown_failure_invites_a_catalog_entry(tmp_path, capsys):
    log = tmp_path / "odd.log"
    log.write_text("com.example.WeirdException: the flux capacitor is empty\n\tat a.B.c(B.java:1)\n")
    code, out = run(capsys, str(log))
    assert code == 0
    assert "UNKNOWN  No catalog entry matches this failure yet." in out


def test_no_failure_report_and_exit_code(fixture_path, capsys):
    code, out = run(capsys, fixture_path("clean_run.log"))
    assert code == 2
    assert "No failure found" in out


def test_top_limits_other_findings(fixture_path, capsys):
    _, out = run(capsys, "--top", "0", fixture_path("executor_oom.log"))
    assert "OTHER FINDINGS" not in out
    _, out = run(capsys, "--top", "1", fixture_path("executor_oom.log"))
    assert out.count("\n  - ") == 1


def test_json_report(fixture_path, capsys):
    code, out = run(capsys, "--format", "json", fixture_path("yarn_memory_kill.log"))
    assert code == 0
    doc = json.loads(out)
    assert doc["tool"] == "spark-explain" and doc["version"] == __version__
    assert doc["status"] == "explained"
    assert doc["lines"] == 11
    root = doc["root_cause"]
    assert root["kind"] == "signal" and root["type"] == "container_killed"
    assert root["details"] == {"used": "12.1 GB", "limit": "12 GB", "memory": "physical"}
    assert root["where"]["line"] == 2
    assert root["known_issue"]["id"] == "SPK-MEM-003"
    assert root["known_issue"]["values"]["limit"] == "12 GB"
    assert all(f["kind"] in ("signal", "exception") for f in doc["other_findings"])


def test_json_for_exceptions_includes_the_chain(fixture_path, capsys):
    _, out = run(capsys, "-f", "json", fixture_path("pyspark_udf_error.log"))
    root = json.loads(out)["root_cause"]
    assert [c["type"] for c in root["chain"]] == ["pyspark.errors.exceptions.captured.PythonException", "ValueError"]
    assert root["frames"][-1] == "/app/jobs/payments.py:14 in parse_amount"
    assert root["known_issue"]["id"] == "SPK-PY-006"
    assert root["known_issue"]["values"]["error"] == "ValueError: invalid literal for int() with base 10: 'n/a'"


def test_json_when_nothing_failed(fixture_path, capsys):
    code, out = run(capsys, "-f", "json", fixture_path("clean_run.log"))
    doc = json.loads(out)
    assert code == 2
    assert doc["status"] == "no_failure" and doc["root_cause"] is None and doc["other_findings"] == []


def test_several_logs_are_one_analysis(fixture_path, capsys):
    _, out = run(capsys, fixture_path("clean_run.log"), fixture_path("executor_oom.log"))
    assert out.splitlines()[0].endswith(": 2 logs, 36 lines")
