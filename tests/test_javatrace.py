from textwrap import dedent

from spark_explain.ingest import parse_lines
from spark_explain.javatrace import parse


def records(text):
    return parse(parse_lines("t.log", dedent(text).strip("\n").splitlines()).lines)


JOB_ABORT = """\
24/01/15 10:21:30 INFO DAGScheduler: ResultStage 2 (save at Job.scala:41) failed in 12.3 s
24/01/15 10:21:33 ERROR FileFormatWriter: Aborting job 9b1c.
org.apache.spark.SparkException: Job aborted due to stage failure: Task 3 in stage 2.0 failed 4 times, most recent failure: Lost task 3.3 in stage 2.0 (TID 41) (10.0.1.5 executor 2): java.lang.OutOfMemoryError: Java heap space
\tat java.base/java.util.Arrays.copyOf(Arrays.java:3537)
\tat org.apache.spark.sql.catalyst.expressions.UnsafeRow.copy(UnsafeRow.java:480)

Driver stacktrace:
\tat org.apache.spark.scheduler.DAGScheduler.failJobAndIndependentStages(DAGScheduler.scala:2672)
\tat org.apache.spark.scheduler.DAGScheduler.abortStage(DAGScheduler.scala:2608)
Caused by: java.lang.OutOfMemoryError: Java heap space
\tat java.base/java.util.Arrays.copyOf(Arrays.java:3537)
\t... 20 more
24/01/15 10:21:34 INFO SparkContext: Invoking stop() from shutdown hook
"""


def test_job_abort_with_cause():
    (top,) = records(JOB_ABORT)
    assert top.type == "org.apache.spark.SparkException"
    assert top.first_line.startswith("Job aborted due to stage failure: Task 3 in stage 2.0 failed 4 times")
    assert top.level == "ERROR"  # from the "Aborting job" record just above
    assert top.line.number == 3
    assert top.end == 12  # the "... 20 more" line
    assert [r.type for r in top.chain()] == ["org.apache.spark.SparkException", "java.lang.OutOfMemoryError"]
    assert top.deepest().message == "Java heap space"
    assert top.deepest().frames == ["java.base/java.util.Arrays.copyOf(Arrays.java:3537)"]


def test_task_failure_embedded_in_the_abort_message_becomes_the_cause():
    text = JOB_ABORT.split("Caused by:")[0]
    (top,) = records(text)
    cause = top.cause
    assert cause is not None
    assert cause.type == "java.lang.OutOfMemoryError"
    assert cause.message == "Java heap space"
    assert cause.frames[0] == "java.base/java.util.Arrays.copyOf(Arrays.java:3537)"
    # the driver frames stay with the SparkException
    assert top.frames[0].startswith("org.apache.spark.scheduler.DAGScheduler.failJobAndIndependentStages")


def test_exception_in_thread_and_nested_causes():
    (top,) = records(
        """
        Exception in thread "main" org.apache.spark.sql.AnalysisException: Job failed
        \tat org.apache.spark.sql.Dataset.ofRows(Dataset.scala:99)
        Caused by: java.util.concurrent.ExecutionException: java.io.IOException: No space left on device
        \tat java.util.concurrent.FutureTask.report(FutureTask.java:122)
        Caused by: java.io.IOException: No space left on device
        \tat java.io.FileOutputStream.writeBytes(Native Method)
        \t... 8 more
        """
    )
    assert top.thread == "main"
    assert [r.short_type for r in top.chain()] == ["AnalysisException", "ExecutionException", "IOException"]
    assert top.deepest().message == "No space left on device"


def test_multi_line_messages_are_kept():
    (top,) = records(
        """
        org.apache.spark.sql.AnalysisException: cannot resolve 'amount' given input columns: [id, amt];
        'Project ['amount]
        +- Relation[id#0L,amt#1] parquet

        \tat org.apache.spark.sql.catalyst.analysis.package$AnalysisErrorAt.failAnalysis(package.scala:42)
        """
    )
    assert top.message.splitlines() == [
        "cannot resolve 'amount' given input columns: [id, amt];",
        "'Project ['amount]",
        "+- Relation[id#0L,amt#1] parquet",
    ]
    assert len(top.frames) == 1


def test_python_traceback_inside_a_java_message():
    (top,) = records(
        """
        24/01/15 10:21:33 ERROR Executor: Exception in task 0.0 in stage 4.0 (TID 12)
        org.apache.spark.api.python.PythonException: Traceback (most recent call last):
          File "/opt/spark/python/lib/pyspark.zip/pyspark/worker.py", line 830, in main
            process()
          File "/app/job.py", line 8, in parse_amount
            return int(s)
        ValueError: invalid literal for int() with base 10: 'n/a'

        \tat org.apache.spark.api.python.BasePythonRunner$ReaderIterator.handlePythonException(PythonRunner.scala:561)
        \tat org.apache.spark.api.python.PythonRunner$$anon$3.read(PythonRunner.scala:767)
        """
    )
    assert top.short_type == "PythonException"
    assert top.message.splitlines()[-1] == "ValueError: invalid literal for int() with base 10: 'n/a'"
    assert len(top.frames) == 2


def test_suppressed_exceptions_and_their_causes_stay_apart():
    (top,) = records(
        """
        java.io.IOException: write failed
        \tat a.B.write(B.java:1)
        \tSuppressed: java.lang.IllegalStateException: close failed
        \t\tat a.B.close(B.java:2)
        \tCaused by: java.lang.RuntimeException: disk gone
        \t\tat a.B.flush(B.java:3)
        Caused by: java.net.SocketException: Connection reset
        \tat a.B.send(B.java:4)
        """
    )
    assert [r.short_type for r in top.chain()] == ["IOException", "SocketException"]
    (sup,) = top.suppressed
    assert sup.short_type == "IllegalStateException"
    assert sup.cause is not None and sup.cause.short_type == "RuntimeException"


def test_task_failures_logged_by_the_scheduler():
    (top,) = records(
        """
        24/01/15 10:21:33 WARN TaskSetManager: Lost task 1.0 in stage 3.0 (TID 9) (ip-10-0-1-5.ec2.internal executor 4): org.apache.spark.shuffle.FetchFailedException: Failed to connect to ip-10-0-1-7/10.0.1.7:7337
        \tat org.apache.spark.storage.ShuffleBlockFetcherIterator.throwFetchFailedException(ShuffleBlockFetcherIterator.scala:1166)
        Caused by: java.io.IOException: Failed to connect to ip-10-0-1-7/10.0.1.7:7337
        \tat org.apache.spark.network.client.TransportClientFactory.createClient(TransportClientFactory.java:285)
        """
    )
    assert top.short_type == "FetchFailedException"
    assert top.level == "WARN"
    assert top.deepest().short_type == "IOException"


def test_py4j_form_and_several_traces():
    found = records(
        """
        : org.apache.spark.SparkException: Job aborted.
        \tat org.apache.spark.sql.execution.datasources.FileFormatWriter$.write(FileFormatWriter.scala:251)
        24/01/15 10:22:00 ERROR Utils: second one
        java.lang.IllegalArgumentException: requirement failed
        \tat scala.Predef$.require(Predef.scala:281)
        """
    )
    assert [r.short_type for r in found] == ["SparkException", "IllegalArgumentException"]
    assert found[0].message == "Job aborted."


def test_ordinary_log_lines_are_not_exceptions():
    assert records(
        """
        24/01/15 10:00:00 INFO SparkContext: Running Spark version 3.5.1
        org.apache.spark.deploy.SparkSubmit: this is not a trace
        com.example.etl.Main started with args [a, b]
        24/01/15 10:00:01 INFO ResourceUtils: No custom resources configured for spark.driver.
        """
    ) == []


def test_python_exception_lines_are_left_to_the_python_parser():
    assert records(
        """
        Traceback (most recent call last):
          File "/app/job.py", line 12, in <module>
            df.write.save(path)
        py4j.protocol.Py4JJavaError: An error occurred while calling o85.save.
        """
    ) == []


def test_exception_without_frames_is_still_found():
    (top,) = records(
        """
        24/01/15 10:21:33 ERROR ApplicationMaster: User class threw exception:
        java.lang.NoSuchMethodError: 'scala.collection.immutable.Seq scala.Predef$.wrapRefArray(java.lang.Object[])'
        24/01/15 10:21:33 INFO ApplicationMaster: Final app status: FAILED
        """
    )
    assert top.short_type == "NoSuchMethodError"
    assert top.frames == []
    assert top.level == "ERROR"
