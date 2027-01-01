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


def test_existing_file_is_accepted(tmp_path):
    log = tmp_path / "driver.log"
    log.write_text("nothing failed\n")
    assert main([str(log)]) == 0


def test_runs_as_a_module():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [SRC, os.environ.get("PYTHONPATH")]))}
    out = subprocess.run([sys.executable, "-m", "spark_explain", "--version"],
                         capture_output=True, text=True, env=env, check=True)
    assert out.stdout.strip() == f"spark-explain {__version__}"
