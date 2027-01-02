"""Past the first lines of a log, routine lines are skipped while reading so memory stays bounded."""

import json

import pytest

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.cli import main
from spark_explain.ingest import expand, parse_lines
from spark_explain.matcher import explain

ROUTINE = "24/01/15 10:00:00 INFO TaskSetManager: Finished task {n}.0 in stage 3.0 (TID {n}) in 812 ms on 10.0.0.4"
FAILURE = [
    "24/01/15 10:05:00 INFO DAGScheduler: ResultStage 3 (save at Job.scala:41) failed",
    "24/01/15 10:05:01 ERROR Executor: Exception in task 7.0 in stage 3.0 (TID 907)",
    "java.lang.OutOfMemoryError: Java heap space",
    "\tat java.util.Arrays.copyOf(Arrays.java:3236)",
    "\tat org.apache.spark.util.collection.ExternalSorter.insertAll(ExternalSorter.scala:194)",
]


def routine(count, start=0):
    return [ROUTINE.format(n=n) for n in range(start, start + count)]


def test_small_logs_are_kept_whole():
    log = parse_lines("job.log", routine(50) + FAILURE, keep_all=100)
    assert len(log.lines) == 55
    assert log.skipped == 0


def test_routine_lines_past_the_budget_are_skipped():
    raw = routine(1000) + FAILURE + routine(500, start=1000)
    log = parse_lines("job.log", raw, keep_all=100)
    assert log.read == len(raw) == log.total
    kept = [line.number for line in log.lines]
    # the first 100 lines, then two lines of context, then the failure with its frames
    assert kept[:100] == list(range(1, 101))
    assert kept[100:] == [999, 1000, 1001, 1002, 1003, 1004, 1005]
    assert log.skipped == len(raw) - 107
    assert log.lines[-1].text.startswith("\tat org.apache.spark.util.collection.ExternalSorter")


def test_the_root_cause_is_the_same_with_or_without_skipping():
    raw = routine(5000) + FAILURE + routine(5000, start=5000)
    catalog = load_catalog()
    full = analyze([parse_lines("job.log", raw, keep_all=0)])
    bounded = analyze([parse_lines("job.log", raw, keep_all=1000)])
    assert bounded.root_cause.title == full.root_cause.title == "java.lang.OutOfMemoryError: Java heap space"
    assert bounded.root_cause.line.number == full.root_cause.line.number == 5003
    assert explain(bounded, catalog)[0].best.entry.id == explain(full, catalog)[0].best.entry.id == "SPK-MEM-001"
    assert bounded.line_count == full.line_count == len(raw)
    assert (bounded.skipped_lines, full.skipped_lines) == (len(raw) - 1007, 0)


def test_routine_lines_that_carry_evidence_are_kept():
    line = ("24/01/15 10:00:00 INFO YarnAllocator: Completed container container_01_000004 on host: n4 "
            "(state: COMPLETE, exit status: 137)")
    log = parse_lines("am.log", routine(300) + [line] + routine(300, start=300), keep_all=100)
    assert any(kept.text.endswith("exit status: 137)") for kept in log.lines)
    assert analyze([log]).root_cause.title.startswith("Exit code 137")


def test_continuation_lines_are_capped():
    raw = routine(200) + ["24/01/15 10:00:00 WARN Something: a very long message follows"]
    raw += [f"  detail {n}" for n in range(3000)]
    log = parse_lines("job.log", raw, keep_all=100)
    assert 1000 < len(log.lines) < 1200


def test_yarn_container_markers_survive_skipping():
    raw = ["Container: container_1705_0001_01_000002 on node-7_8041", "LogType:stderr", "LogContents:"]
    raw += routine(400) + FAILURE + ["End of LogType:stderr"]
    raw += ["Container: container_1705_0001_01_000003 on node-8_8041", "LogType:stderr", "LogContents:"]
    raw += routine(400, start=400) + ["End of LogType:stderr"]
    parts = expand(parse_lines("app.log", raw, keep_all=50))
    assert [p.source for p in parts] == [
        "app.log container_1705_0001_01_000002/stderr",
        "app.log container_1705_0001_01_000003/stderr",
    ]
    first = parts[0]
    assert first.total == 405 and first.skipped == 405 - len(first.lines)
    assert analyze(parts[:1]).root_cause.title == "java.lang.OutOfMemoryError: Java heap space"


def test_command_line_reports_what_it_skipped(tmp_path, capsys):
    path = tmp_path / "big.log"
    path.write_text("\n".join(routine(3000) + FAILURE) + "\n")
    assert main([str(path), "--keep-lines", "1000"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].endswith(f"{path}, 3,005 lines (1,998 routine lines skipped)")
    assert main([str(path), "--keep-lines", "0", "-f", "json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert (doc["lines"], doc["lines_skipped"]) == (3005, 0)
    with pytest.raises(SystemExit) as exit_:
        main([str(path), "--keep-lines", "-1"])
    assert exit_.value.code == 1
    assert "--keep-lines: must be 0 or more" in capsys.readouterr().err
