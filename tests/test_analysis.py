from spark_explain import signals
from spark_explain.analysis import analyze, normalize
from spark_explain.ingest import parse_lines, read_inputs


def analyze_file(path):
    return analyze(read_inputs([path]))


def analyze_text(text):
    return analyze([parse_lines("t.log", text.splitlines())])


def test_executor_oom_is_the_root_cause_not_the_job_abort(fixture_path):
    result = analyze_file(fixture_path("executor_oom.log"))
    root = result.root_cause
    assert root.type == "java.lang.OutOfMemoryError"
    assert root.title == "java.lang.OutOfMemoryError: Java heap space"
    # two WARN task failures plus the job abort's cause, merged into one finding
    assert root.count == 3
    assert [r.short_type for r in root.chain] == ["SparkException", "OutOfMemoryError"]
    # shutdown noise is found but ranked low
    noise = [f for f in result.findings if f.type == "java.lang.InterruptedException"]
    assert noise and noise[0] is not root


def test_container_kill_beats_the_generic_abort(fixture_path):
    root = analyze_file(fixture_path("yarn_memory_kill.log")).root_cause
    assert root.kind == "signal"
    assert root.signal.kind == signals.CONTAINER_KILLED
    assert root.count >= 3
    assert root.line.number == 2


def test_pyspark_analysis_error_with_error_class(fixture_path):
    root = analyze_file(fixture_path("pyspark_unresolved_column.log")).root_cause
    assert root.error_class == "UNRESOLVED_COLUMN.WITH_SUGGESTION"
    assert root.sqlstate == "42703"
    assert root.record.language == "python"


def test_udf_error_points_at_user_code(fixture_path):
    root = analyze_file(fixture_path("pyspark_udf_error.log")).root_cause
    assert root.title == "ValueError: invalid literal for int() with base 10: 'n/a'"
    assert root.record.frames[-1] == "/app/jobs/payments.py:14 in parse_amount"
    assert root.count == 2  # executor side and driver side


def test_clean_run_has_no_root_cause(fixture_path):
    result = analyze_file(fixture_path("clean_run.log"))
    assert result.root_cause is None
    assert result.line_count == 4


def test_wrappers_are_skipped_even_in_the_middle_of_a_chain():
    root = analyze_text(
        "org.apache.spark.SparkException: Job aborted.\n"
        "\tat a.B.c(B.scala:1)\n"
        "Caused by: java.util.concurrent.ExecutionException: x\n"
        "\tat a.B.d(B.scala:2)\n"
        "Caused by: java.io.FileNotFoundException: s3://bucket/part-0001.parquet (No such file)\n"
        "\tat a.B.e(B.scala:3)\n"
    ).root_cause
    assert root.record.short_type == "FileNotFoundException"


def test_error_level_beats_warn_for_different_errors():
    root = analyze_text(
        "24/01/15 10:00:00 WARN BlockManager: Failed to fetch, retrying\n"
        "java.io.IOException: Connection reset by peer\n"
        "\tat a.B.c(B.java:1)\n"
        "24/01/15 10:00:05 ERROR Executor: Exception in task 1.0\n"
        "java.lang.IllegalArgumentException: Wrong FS: s3://b/x, expected: hdfs://nn\n"
        "\tat a.B.d(B.java:2)\n"
    ).root_cause
    assert root.record.short_type == "IllegalArgumentException"


def test_findings_are_ordered_by_score_then_position():
    result = analyze_text(
        "java.lang.IllegalStateException: first\n\tat a.B.c(B.java:1)\n"
        "java.lang.IllegalStateException: second\n\tat a.B.c(B.java:1)\n"
    )
    assert [f.record.message for f in result.findings] == ["first", "second"]


def test_normalize_ignores_ids_and_numbers():
    assert normalize("Lost task 3.1 in stage 2.0 (TID 39) (10.0.1.6 executor 3)") == normalize(
        "Lost task 7.0 in stage 9.0 (TID 120) (10.0.1.9 executor 11)"
    )
    assert normalize("block 0x1f3a of 9b1c4a2e-5d0f-4a51-9d1e-0c2d9f6b7a10") == "block N of N"


def test_a_bare_cause_does_not_hide_the_message_above_it():
    root = analyze_text(
        "org.apache.spark.SparkException: Could not execute broadcast in 300 secs.\n"
        "\tat a.B.c(B.scala:1)\n"
        "Caused by: java.util.concurrent.TimeoutException\n"
        "\tat a.B.d(B.scala:2)\n"
    ).root_cause
    assert root.title == "org.apache.spark.SparkException: Could not execute broadcast in 300 secs."


def test_a_bare_exception_alone_is_still_reported():
    root = analyze_text("java.lang.NullPointerException\n\tat a.B.c(B.java:1)\n").root_cause
    assert root.title == "java.lang.NullPointerException"


def test_evidence_is_a_thrown_copy_not_one_quoted_in_an_abort_message():
    result = analyze_text(
        "24/01/15 10:21:30 ERROR Executor: Exception in task 3.3 in stage 2.0 (TID 41)\n"
        "java.lang.OutOfMemoryError: Java heap space\n"
        "\tat java.base/java.util.Arrays.copyOf(Arrays.java:3537)\n"
        "24/01/15 10:21:33 ERROR ApplicationMaster: User class threw exception\n"
        "org.apache.spark.SparkException: Job aborted due to stage failure: Task 3 in stage 2.0 failed 4 times, "
        "most recent failure: Lost task 3.3 in stage 2.0 (TID 41) (h executor 2): java.lang.OutOfMemoryError: Java heap space\n"
        "Driver stacktrace:\n"
        "\tat org.apache.spark.scheduler.DAGScheduler.abortStage(DAGScheduler.scala:2607)\n"
    )
    root = result.root_cause
    assert root.line.number == 2  # the executor's trace, not line 5's quote
    assert root.count == 2
    assert not root.record.quoted
