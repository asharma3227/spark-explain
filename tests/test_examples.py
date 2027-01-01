import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_example_reports_are_current():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "generate.py"), "--check"], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_every_example_log_has_reports():
    logs = sorted(p.stem for p in (ROOT / "examples" / "logs").iterdir())
    reports = {p.name for p in (ROOT / "examples" / "reports").iterdir()}
    assert len(logs) >= 5
    for stem in logs:
        assert {f"{stem}.txt", f"{stem}.md"} <= reports
    assert {"all-logs.txt", "all-logs.md", "dashboard.html"} <= reports
