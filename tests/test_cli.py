import os
import subprocess
import sys
from pathlib import Path

import pytest

from spark_explain import __version__
from spark_explain.cli import main

SRC = str(Path(__file__).resolve().parents[1] / "src")


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"spark-explain {__version__}"


def test_missing_input_is_a_one_line_usage_error(tmp_path, capsys):
    missing = tmp_path / "driver.log"
    assert main([str(missing)]) == 1
    err = capsys.readouterr().err
    assert err.strip() == f"spark-explain: error: no such file or folder: {missing}"


def test_log_without_failure_exits_2(fixture_path, capsys):
    assert main([fixture_path("clean_run.log")]) == 2
    assert capsys.readouterr().out.strip() == "No failure found in 4 lines."


def test_prints_the_root_cause(fixture_path, capsys):
    assert main([fixture_path("executor_oom.log")]) == 0
    out = capsys.readouterr().out
    assert "Root cause: java.lang.OutOfMemoryError: Java heap space" in out
    assert "executor_oom.log:24 (seen 3 times)" in out  # the ERROR copy, not the first WARN
    assert "chain: SparkException -> OutOfMemoryError" in out


def test_reads_standard_input(fixture_path, monkeypatch, capsys):
    import io

    with open(fixture_path("yarn_memory_kill.log")) as fh:
        monkeypatch.setattr("sys.stdin", io.StringIO(fh.read()))
    assert main(["-"]) == 0
    assert "Root cause: Container killed for exceeding its physical memory limit" in capsys.readouterr().out


def test_unreadable_file_is_a_one_line_error(tmp_path, capsys):
    locked = tmp_path / "locked.log"
    locked.write_text("x")
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("running with permissions that ignore file modes")
        assert main([str(locked)]) == 1
        assert capsys.readouterr().err.startswith("spark-explain: error: cannot read ")
    finally:
        locked.chmod(0o644)


def test_runs_as_a_module():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [SRC, os.environ.get("PYTHONPATH")]))}
    out = subprocess.run([sys.executable, "-m", "spark_explain", "--version"],
                         capture_output=True, text=True, env=env, check=True)
    assert out.stdout.strip() == f"spark-explain {__version__}"
