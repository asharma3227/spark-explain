from textwrap import dedent

from spark_explain import pytrace
from spark_explain.ingest import parse_lines
from spark_explain.traces import find_exceptions


def lines(text):
    return parse_lines("driver.log", dedent(text).strip("\n").splitlines()).lines


PY4J_SAVE = """\
Traceback (most recent call last):
  File "/app/job.py", line 21, in <module>
    df.write.mode("overwrite").parquet(out)
  File "/usr/lib/spark/python/lib/pyspark.zip/pyspark/sql/readwriter.py", line 1721, in parquet
    self._jwrite.parquet(path)
  File "/usr/lib/spark/python/lib/py4j-0.10.9.7-src.zip/py4j/java_gateway.py", line 1322, in __call__
    return_value = get_return_value(
                   ^^^^^^^^^^^^^^^^^
  File "/usr/lib/spark/python/lib/py4j-0.10.9.7-src.zip/py4j/protocol.py", line 326, in get_return_value
    raise Py4JJavaError(
py4j.protocol.Py4JJavaError: An error occurred while calling o85.parquet.
: org.apache.spark.SparkException: Job aborted due to stage failure: Task 0 in stage 1.0 failed 4 times, most recent failure: Lost task 0.3 in stage 1.0 (TID 4) (10.0.0.9 executor 1): java.io.IOException: No space left on device
\tat java.base/java.io.FileOutputStream.writeBytes(Native Method)

Driver stacktrace:
\tat org.apache.spark.scheduler.DAGScheduler.failJobAndIndependentStages(DAGScheduler.scala:2672)
Caused by: java.io.IOException: No space left on device
\tat java.base/java.io.FileOutputStream.writeBytes(Native Method)
\t... 1 more

"""


def test_traceback_frames_type_and_message():
    (record,) = pytrace.parse(lines(PY4J_SAVE))
    assert record.language == "python"
    assert record.type == "py4j.protocol.Py4JJavaError"
    assert record.message == "An error occurred while calling o85.parquet."
    assert record.frames[0] == "/app/job.py:21 in <module>"
    assert len(record.frames) == 4  # caret lines are not frames


def test_py4j_error_is_joined_to_the_java_error():
    (top,) = find_exceptions(lines(PY4J_SAVE))
    assert [r.short_type for r in top.chain()] == ["Py4JJavaError", "SparkException", "IOException"]
    assert top.deepest().message == "No space left on device"
    assert top.cause.language == "java"


def test_udf_failure_on_the_driver_unwraps_to_the_worker_error():
    (top,) = find_exceptions(
        lines(
            """
            Traceback (most recent call last):
              File "/app/job.py", line 30, in <module>
                df.collect()
              File "/usr/lib/spark/python/pyspark/errors/exceptions/captured.py", line 185, in deco
                raise converted from None
            pyspark.errors.exceptions.captured.PythonException:
              An exception was thrown from the Python worker. Please see the stack trace below.
            Traceback (most recent call last):
              File "/app/job.py", line 8, in parse_amount
                return int(s)
            ValueError: invalid literal for int() with base 10: 'n/a'
            """
        )
    )
    assert [r.short_type for r in top.chain()] == ["PythonException", "ValueError"]
    assert top.deepest().message == "invalid literal for int() with base 10: 'n/a'"
    assert top.deepest().frames == ["/app/job.py:8 in parse_amount"]


def test_udf_failure_in_an_executor_log_unwraps_to_the_worker_error():
    found = find_exceptions(
        lines(
            """
            24/01/15 10:21:33 ERROR Executor: Exception in task 0.0 in stage 4.0 (TID 12)
            org.apache.spark.api.python.PythonException: Traceback (most recent call last):
              File "/opt/spark/python/lib/pyspark.zip/pyspark/worker.py", line 830, in main
                process()
              File "/app/job.py", line 8, in parse_amount
                return int(s)
            ValueError: invalid literal for int() with base 10: 'n/a'

            \tat org.apache.spark.api.python.BasePythonRunner$ReaderIterator.handlePythonException(PythonRunner.scala:561)
            """
        )
    )
    (top,) = found  # the traceback inside the Java message is not reported twice
    assert [r.short_type for r in top.chain()] == ["PythonException", "ValueError"]
    assert top.deepest().level == "ERROR"
    assert top.deepest().frames[-1] == "/app/job.py:8 in parse_amount"


def test_chained_python_exceptions():
    (top,) = pytrace.parse(
        lines(
            """
            Traceback (most recent call last):
              File "/app/config.py", line 3, in load
                return json.load(fh)
            json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)

            The above exception was the direct cause of the following exception:

            Traceback (most recent call last):
              File "/app/job.py", line 5, in <module>
                cfg = load()
            RuntimeError: could not read job config
            """
        )
    )
    assert [r.short_type for r in top.chain()] == ["RuntimeError", "JSONDecodeError"]


def test_analysis_exception_keeps_the_plan_in_its_message():
    (top,) = pytrace.parse(
        lines(
            """
            Traceback (most recent call last):
              File "/app/job.py", line 9, in <module>
                df.select("amount").show()
            pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `amount` cannot be resolved. Did you mean one of the following? [`amt`, `id`]. SQLSTATE: 42703;
            'Project ['amount]
            +- Relation [id#0L,amt#1] parquet

            24/01/15 10:21:34 INFO SparkContext: Invoking stop() from shutdown hook
            """
        )
    )
    assert top.short_type == "AnalysisException"
    assert top.message.splitlines()[1:] == ["'Project ['amount]", "+- Relation [id#0L,amt#1] parquet"]


def test_traceback_without_an_exception_line_is_ignored():
    assert pytrace.parse(lines('Traceback (most recent call last):\n  File "x.py", line 1, in <module>\n')) == []
