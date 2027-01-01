from spark_explain.analysis import analyze
from spark_explain.ingest import clean_line, read_inputs


def test_airflow_prefix_then_the_spark_prefix():
    assert clean_line(
        "[2024-01-15, 10:21:33 UTC] {spark_submit.py:521} INFO - 24/01/15 10:21:33 ERROR Executor: boom"
    ) == ("boom", "ERROR")
    assert clean_line("[2024-01-15 10:21:33,123] {spark_submit.py:521} INFO - 2024-01-15 10:21:33 WARN X: w") == (
        "w", "WARN"
    )
    assert clean_line("[2024-01-15T10:21:33.123+0000] {subprocess.py:93} INFO - plain output") == ("plain output", None)


def test_relayed_lines_without_a_prefix_are_continuations():
    text, level = clean_line("[2024-01-15, 10:21:33 UTC] {spark_submit.py:521} INFO - at a.B.c(B.java:1)")
    assert (text, level) == ("at a.B.c(B.java:1)", None)


def test_airflow_own_records_keep_their_level():
    assert clean_line("[2024-01-15, 10:21:35 UTC] {taskinstance.py:2731} ERROR - Task failed with exception") == (
        "Task failed with exception", "ERROR"
    )


def test_spark_failure_is_the_root_cause_not_the_airflow_wrapper(fixture_path):
    result = analyze(read_inputs([fixture_path("airflow_spark_submit.log")]))
    root = result.root_cause
    assert root.title == "java.io.IOException: No space left on device"
    assert root.line.number == 8  # the Caused by line, relayed by spark_submit.py
    titles = [f.title for f in result.findings]
    airflow = [t for t in titles if "AirflowException" in t]
    assert airflow and titles.index(airflow[0]) > 0


def test_stripped_python_traceback_is_still_read(fixture_path):
    result = analyze(read_inputs([fixture_path("airflow_spark_submit.log")]))
    py4j = [r for r in result.exceptions if r.short_type == "Py4JJavaError"]
    assert py4j and py4j[0].frames == ["/app/jobs/orders.py:44 in <module>"]
