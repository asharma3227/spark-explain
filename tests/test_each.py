import json
import shutil

import pytest

from spark_explain.batch import analyze_each, group_causes, render_each_text
from spark_explain.catalog import load_catalog
from spark_explain.cli import main
from spark_explain.ingest import read_inputs


@pytest.fixture
def folder(tmp_path, fixture_path):
    for name in ("executor_oom.log", "clean_run.log", "unknown_failure.log", "yarn_memory_kill.log"):
        shutil.copy(fixture_path(name), tmp_path / name)
    shutil.copy(fixture_path("executor_oom.log"), tmp_path / "executor_oom_retry.log")
    return tmp_path


def test_each_log_gets_its_own_root_cause(folder):
    results = analyze_each(read_inputs([str(folder)]), load_catalog())
    by_name = {r.source.rsplit("/", 1)[-1]: r for r in results}
    assert len(results) == 5
    assert by_name["clean_run.log"].root is None
    assert by_name["executor_oom.log"].entry_id == "SPK-MEM-001"
    assert by_name["yarn_memory_kill.log"].entry_id == "SPK-MEM-003"
    assert by_name["unknown_failure.log"].root is not None and by_name["unknown_failure.log"].entry_id is None


def test_causes_are_grouped_most_common_first(folder):
    causes = group_causes(analyze_each(read_inputs([str(folder)]), load_catalog()))
    assert [(c.entry_id, len(c.sources)) for c in causes][0] == ("SPK-MEM-001", 2)
    unknown = [c for c in causes if c.entry_id is None]
    assert len(unknown) == 1 and unknown[0].title.startswith("org.apache.iceberg.exceptions.CommitFailedException")
    assert sum(len(c.sources) for c in causes) == 4  # the clean log has no cause


def test_yarn_containers_are_separate_logs(fixture_path):
    results = analyze_each(read_inputs([fixture_path("yarn_aggregated.log")]), load_catalog())
    assert len(results) > 1
    assert all("container_" in r.source for r in results)


def test_text_summary(folder, capsys):
    assert main(["--each", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "5 logs, 4 with a failure, 3 explained by the catalog" in out
    assert "no failure found" in out
    assert "  2 logs  SPK-MEM-001  Out of Java heap memory" in out
    assert all(len(line) <= 100 for line in out.splitlines())


def test_long_names_keep_their_end():
    from spark_explain.analysis import analyze
    from spark_explain.batch import LogResult

    name = "/very/long/folder/" * 5 + "executor-17.log"
    text = render_each_text([LogResult(name, analyze([]), [])])
    row = text.splitlines()[3]
    assert row.startswith("...") and "executor-17.log" in row


def test_json_summary(folder, capsys):
    assert main(["--each", "--format", "json", str(folder)]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["summary"]["logs"] == 5 and doc["summary"]["failed"] == 4 and doc["summary"]["explained"] == 3
    first = doc["summary"]["causes"][0]
    assert first["entry"] == "SPK-MEM-001" and first["count"] == 2 and len(first["sources"]) == 2
    assert [log["status"] for log in doc["logs"]].count("no_failure") == 1
    assert all(log["tool"] == "spark-explain" for log in doc["logs"])


def test_markdown_summary(folder, capsys):
    assert main(["--each", "--format", "markdown", str(folder)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## spark-explain: 4 of 5 logs failed")
    assert "| Log | Root cause | Known issue |" in out
    assert "- **SPK-MEM-001** Out of Java heap memory: 2 logs" in out
    assert "- **unknown** org.apache.iceberg.exceptions.CommitFailedException" in out


def test_no_failure_in_any_log_exits_2(fixture_path, capsys):
    assert main(["--each", fixture_path("clean_run.log")]) == 2
    assert "1 log, 0 with a failure" in capsys.readouterr().out
    assert main(["--each", "--format", "markdown", fixture_path("clean_run.log")]) == 2
    assert capsys.readouterr().out.startswith("## spark-explain: no failure in 1 log")


def test_each_does_not_combine_with_suggestions(fixture_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--each", "--ai", fixture_path("executor_oom.log")])
    assert exc.value.code == 1
    assert "--each cannot be combined" in capsys.readouterr().err
