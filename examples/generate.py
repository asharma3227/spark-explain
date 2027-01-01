"""Regenerate the example reports from the example logs.

    python examples/generate.py          # rewrite examples/reports/
    python examples/generate.py --check  # exit 1 if any report is out of date

Run from anywhere; paths in the reports are relative to the repository root
so they are the same on every machine. The test suite runs --check, so the
examples always show what the current version prints.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = Path("examples/logs")
REPORTS = ROOT / "examples" / "reports"


def spark_explain(*args: str) -> str:
    from spark_explain.cli import main

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        main(list(args))
    return out.getvalue()


def expected() -> dict[str, str]:
    """Report file name -> its contents."""
    reports: dict[str, str] = {}
    for log in sorted((ROOT / LOGS).iterdir()):
        name = str(LOGS / log.name)
        stem = log.stem
        reports[f"{stem}.txt"] = spark_explain(name)
        reports[f"{stem}.md"] = spark_explain("--format", "markdown", name)
    reports["skewed-join-oom.html"] = spark_explain("--format", "html", str(LOGS / "skewed-join-oom.log"))
    reports["all-logs.txt"] = spark_explain("--each", str(LOGS))
    reports["all-logs.md"] = spark_explain("--each", "--format", "markdown", str(LOGS))
    reports["dashboard.html"] = spark_explain("--each", "--format", "html", str(LOGS))
    return reports


def main(argv: list[str]) -> int:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "src"))
    want = expected()
    if "--check" in argv:
        have = {p.name: p.read_text(encoding="utf-8") for p in REPORTS.iterdir()} if REPORTS.is_dir() else {}
        stale = sorted(n for n in want.keys() | have.keys() if want.get(n) != have.get(n))
        for name in stale:
            print(f"out of date: examples/reports/{name}")
        if stale:
            print("run: python examples/generate.py")
        return 1 if stale else 0
    REPORTS.mkdir(exist_ok=True)
    for old in REPORTS.iterdir():
        if old.name not in want:
            old.unlink()
    for name, text in want.items():
        (REPORTS / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(want)} reports to examples/reports/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
