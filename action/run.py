"""Run spark-explain inside the GitHub Action (see action.yml).

Reads the action's inputs from INPUT_* variables, writes the Markdown report
to the job summary, sets the step outputs, adds an error annotation for the
root cause and exits non-zero when ``fail-on`` says the step should fail.
"""

from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

FAIL_ON = ("never", "failure", "unexplained")


def words(value: str) -> list[str]:
    return value.split()


def expand(patterns: list[str]) -> list[str]:
    """Expand glob patterns; a pattern that matches nothing is kept, so spark-explain reports it."""
    out: list[str] = []
    for pattern in patterns:
        found = sorted(glob.glob(pattern, recursive=True)) if glob.has_magic(pattern) else []
        out.extend(found or [pattern])
    return out


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "spark_explain", *args], capture_output=True, text=True)


def escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def summarise(doc: dict, each: bool) -> tuple[str, str, str, dict | None]:
    """status, root cause, entry ids and the root cause dict of the first failing log."""
    if not each:
        root = doc.get("root_cause")
        entry = (root or {}).get("known_issue") or {}
        return doc["status"], (root or {}).get("title", ""), entry.get("id", ""), root
    logs = [log for log in doc["logs"] if log["status"] != "no_failure"]
    if not logs:
        return "no_failure", "", "", None
    status = "unexplained" if any(log["status"] == "unexplained" for log in logs) else "explained"
    entries = [c["entry"] for c in doc["summary"]["causes"] if c["entry"]]
    return status, logs[0]["root_cause"]["title"], ",".join(entries), logs[0]["root_cause"]


def annotation(root: dict, status: str) -> str:
    known = root.get("known_issue") or {}
    title = f"{known['id']}: {known['title']}" if known else "spark-explain: unknown failure"
    props = [f"title={escape_property(title)}"]
    where = root.get("where") or {}
    path = where.get("source", "")
    workspace = os.environ.get("GITHUB_WORKSPACE", "")
    if path and workspace and Path(path).is_file():
        try:
            rel = Path(path).resolve().relative_to(Path(workspace).resolve())
            props = [f"file={escape_property(str(rel))}", f"line={where.get('line', 1)}", *props]
        except ValueError:
            pass  # outside the workspace: GitHub cannot link to it
    level = "error" if status != "no_failure" else "notice"
    return f"::{level} {','.join(props)}::{escape_data(root.get('title', ''))}"


def set_outputs(values: dict[str, str]) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if not target:
        return
    with open(target, "a", encoding="utf-8") as f:
        for key, value in values.items():
            f.write(f"{key}<<SPARK_EXPLAIN_EOF\n{value}\nSPARK_EXPLAIN_EOF\n")


def main() -> int:
    logs = expand(words(os.environ.get("INPUT_LOGS", "")))
    if not logs:
        print("::error title=spark-explain::the logs input is empty")
        return 1
    fail_on = os.environ.get("INPUT_FAIL_ON", "never").strip() or "never"
    if fail_on not in FAIL_ON:
        print(f"::error title=spark-explain::fail-on must be one of {', '.join(FAIL_ON)}, not {fail_on!r}")
        return 1
    each = os.environ.get("INPUT_EACH", "false").strip().lower() == "true"
    args = [arg for d in words(os.environ.get("INPUT_CATALOG", "")) for arg in ("--catalog", d)]
    if each:
        args.append("--each")

    result = run([*args, "--format", "json", *logs])
    if result.returncode not in (0, 2):
        sys.stderr.write(result.stderr)
        message = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "spark-explain failed"
        print(f"::error title=spark-explain::{escape_data(message)}")
        return 1
    doc = json.loads(result.stdout)
    report = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "spark-explain.json"
    report.write_text(result.stdout, encoding="utf-8")

    markdown = run([*args, "--format", "markdown", *logs]).stdout
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(markdown + "\n")
    print(run([*args, *logs]).stdout, end="")  # the text report, for the step's own log

    status, root_cause, entry, root = summarise(doc, each)
    set_outputs({"status": status, "root-cause": root_cause, "entry": entry, "report": str(report)})
    if root is not None:
        print(annotation(root, status))
    if fail_on == "failure" and status != "no_failure":
        return 1
    if fail_on == "unexplained" and status == "unexplained":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
