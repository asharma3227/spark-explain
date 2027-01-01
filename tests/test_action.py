"""The GitHub Action's script (action/run.py), run the way the runner runs it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "action" / "run.py"


def run_action(tmp_path, **inputs):
    summary, output = tmp_path / "summary.md", tmp_path / "output.txt"
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "GITHUB_STEP_SUMMARY": str(summary),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_WORKSPACE": str(ROOT),
        "RUNNER_TEMP": str(tmp_path),
    }
    env.update({f"INPUT_{k.upper()}": v for k, v in inputs.items()})
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True)
    outputs = {}
    if output.exists():
        lines = output.read_text().splitlines()
        for i, line in enumerate(lines):
            if line.endswith("<<SPARK_EXPLAIN_EOF"):
                outputs[line.split("<<")[0]] = lines[i + 1] if lines[i + 1] != "SPARK_EXPLAIN_EOF" else ""
    return proc, outputs, summary.read_text() if summary.exists() else ""


def test_explained_failure(tmp_path):
    proc, outputs, summary = run_action(tmp_path, logs="tests/fixtures/executor_oom.log")
    assert proc.returncode == 0, proc.stderr
    assert outputs["status"] == "explained"
    assert outputs["entry"] == "SPK-MEM-001"
    assert outputs["root-cause"] == "java.lang.OutOfMemoryError: Java heap space"
    assert Path(outputs["report"]).is_file()
    assert summary.startswith("## spark-explain: Out of Java heap memory")
    assert "ROOT CAUSE" in proc.stdout  # the text report goes to the step log
    assert (
        "::error file=tests/fixtures/executor_oom.log,line=24,title=SPK-MEM-001%3A Out of Java heap memory"
        "::java.lang.OutOfMemoryError: Java heap space"
    ) in proc.stdout


@pytest.mark.parametrize(
    ("log", "fail_on", "code"),
    [
        ("executor_oom.log", "unexplained", 0),
        ("pyspark_udf_error.log", "unexplained", 1),
        ("executor_oom.log", "failure", 1),
        ("clean_run.log", "failure", 0),
        ("pyspark_udf_error.log", "never", 0),
    ],
)
def test_fail_on(tmp_path, log, fail_on, code):
    proc, outputs, _ = run_action(tmp_path, logs=f"tests/fixtures/{log}", fail_on=fail_on)
    assert proc.returncode == code, proc.stdout + proc.stderr


def test_no_failure(tmp_path):
    proc, outputs, summary = run_action(tmp_path, logs="tests/fixtures/clean_run.log")
    assert proc.returncode == 0
    assert outputs == {"status": "no_failure", "root-cause": "", "entry": "", "report": outputs["report"]}
    assert "::error" not in proc.stdout
    assert summary.startswith("## spark-explain: no failure found")


def test_globs_and_each(tmp_path):
    proc, outputs, summary = run_action(
        tmp_path, logs="tests/fixtures/executor_*.log\ntests/fixtures/yarn_memory_kill.log", each="true"
    )
    assert proc.returncode == 0, proc.stderr
    assert outputs["status"] == "explained"
    assert set(outputs["entry"].split(",")) == {"SPK-MEM-001", "SPK-MEM-003"}
    assert summary.startswith("## spark-explain: 2 of 2 logs failed")


def test_extra_catalog(tmp_path):
    folder = tmp_path / "team"
    folder.mkdir()
    (folder / "SPK-MEM-001.yaml").write_text(
        (ROOT / "src/spark_explain/catalog/entries/SPK-MEM-001.yaml").read_text().replace(
            "title: Out of Java heap memory", "title: Heap full - see the team runbook"
        )
    )
    proc, outputs, summary = run_action(tmp_path, logs="tests/fixtures/executor_oom.log", catalog=str(folder))
    assert proc.returncode == 0, proc.stderr
    assert summary.startswith("## spark-explain: Heap full - see the team runbook")


def test_bad_inputs(tmp_path):
    proc, _, _ = run_action(tmp_path, logs="tests/fixtures/missing.log")
    assert proc.returncode == 1
    assert "::error title=spark-explain::spark-explain: error: no such file or folder" in proc.stdout
    proc, _, _ = run_action(tmp_path, logs="")
    assert proc.returncode == 1 and "logs input is empty" in proc.stdout
    proc, _, _ = run_action(tmp_path, logs="tests/fixtures/executor_oom.log", fail_on="sometimes")
    assert proc.returncode == 1 and "fail-on must be one of" in proc.stdout


def test_action_metadata_matches_the_script():
    meta = yaml.safe_load((ROOT / "action.yml").read_text())
    assert set(meta["inputs"]) == {"logs", "catalog", "each", "fail-on", "python"}
    assert set(meta["outputs"]) == {"status", "root-cause", "entry", "report"}
    env = meta["runs"]["steps"][1]["env"]
    assert {k for k in env if k.startswith("INPUT_")} == {"INPUT_LOGS", "INPUT_CATALOG", "INPUT_EACH", "INPUT_FAIL_ON"}
