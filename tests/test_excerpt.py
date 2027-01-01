from spark_explain.analysis import analyze
from spark_explain.excerpt import build_excerpt
from spark_explain.ingest import parse_lines, read_inputs


def excerpt_of(path, **kw):
    return build_excerpt(analyze(read_inputs([path])), **kw)


def test_java_block_context_and_signals(fixture_path):
    ex = excerpt_of(fixture_path("executor_oom.log"))
    text = ex.text
    numbers = [line.number for line in ex.lines]
    assert numbers == sorted(numbers)
    # three lines of context, then the whole job-abort block (it has few frames)
    assert "executor_oom.log:15| Aborting job 9b1c4a2e" in text
    assert "executor_oom.log:16| org.apache.spark.SparkException: Job aborted due to stage failure" in text
    assert "executor_oom.log:24| Caused by: java.lang.OutOfMemoryError: Java heap space" in text
    # the stage-failure signal and the other findings are included, with gaps marked
    assert "executor_oom.log:14| Task 3 in stage 2.0 failed 4 times; aborting job" in text
    assert "\n...\n" in text
    # IPs are redacted and counted
    assert "10.0.1.5" not in text and "<ip>" in text
    assert ex.redactions["ipv4"] >= 1


def test_frames_are_capped_per_exception():
    frames = "".join(f"\tat a.B.m{n}(B.java:{n})\n" for n in range(40))
    text = "java.lang.IllegalStateException: boom\n" + frames + "Caused by: java.io.IOException: disk\n" + frames
    ex = build_excerpt(analyze([parse_lines("x.log", text.splitlines())]), max_frames=3)
    assert sum("\tat a.B" in line.text for line in ex.lines) == 6
    assert "Caused by: java.io.IOException: disk" in ex.text


def test_python_traceback_starts_at_traceback_line(fixture_path):
    ex = excerpt_of(fixture_path("pyspark_unresolved_column.log"))
    text = ex.text
    assert "pyspark_unresolved_column.log:3| Traceback (most recent call last):" in text
    assert '  File "/app/jobs/orders.py", line 27, in <module>' in text
    assert "[UNRESOLVED_COLUMN.WITH_SUGGESTION]" in text


def test_signal_root_cause_shows_following_lines(fixture_path):
    ex = excerpt_of(fixture_path("yarn_memory_kill.log"))
    assert ex.lines[0].number == 1
    assert "Container killed by YARN for exceeding physical memory limits" in ex.text
    assert "<host>" in ex.text and "ip-10-0-1-5" not in ex.text


def test_limits_mark_the_excerpt_truncated(fixture_path):
    ex = excerpt_of(fixture_path("executor_oom.log"), max_lines=5)
    assert len(ex) == 5 and ex.truncated
    assert ex.text.endswith("... (excerpt truncated)")


def test_file_names_not_full_paths(fixture_path):
    ex = excerpt_of(fixture_path("executor_oom.log"))
    assert "/fixtures/" not in ex.text


def test_no_failure_gives_an_empty_excerpt(fixture_path):
    ex = excerpt_of(fixture_path("clean_run.log"))
    assert len(ex) == 0 and ex.text == ""
