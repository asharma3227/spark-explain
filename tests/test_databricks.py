from spark_explain import javatrace, pytrace
from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import parse_lines, read_inputs
from spark_explain.matcher import explain


def best_id(result):
    return explain(result, load_catalog())[0].best.entry.id


def _log(text):
    return parse_lines("cell", text.splitlines())


def _lines(text):
    return _log(text).lines


def test_notebook_py4j_error_reads_the_java_cause(fixture_path):
    result = analyze(read_inputs([fixture_path("databricks_notebook.txt")]))
    root = result.root_cause
    assert root.title == "java.lang.OutOfMemoryError: Java heap space"
    py4j = [r for r in result.exceptions if r.short_type == "Py4JJavaError"][0]
    assert py4j.start == 1  # the dashed rule above the header
    assert py4j.frames == [
        "<command-3366470556371234>:7",
        "/databricks/spark/python/pyspark/instrumentation_utils.py:48 in _wrap_function.<locals>.wrapper",
        "/databricks/spark/python/pyspark/sql/readwriter.py:1841 in DataFrameWriter.saveAsTable",
        "/databricks/spark/python/lib/py4j-0.10.9.7-src.zip/py4j/java_gateway.py:1355 in JavaMember.__call__",
        "/databricks/spark/python/lib/py4j-0.10.9.7-src.zip/py4j/protocol.py:326 in get_return_value",
    ]
    assert py4j.cause is not None and py4j.cause.short_type == "SparkException"
    assert best_id(result) == "SPK-MEM-001"


def test_notebook_analysis_exception_is_one_finding(fixture_path):
    result = analyze(read_inputs([fixture_path("databricks_analysis.txt")]))
    assert len(result.exceptions) == 1
    root = result.root_cause.record
    assert root.error_class == "UNRESOLVED_COLUMN.WITH_SUGGESTION"
    assert root.frames[0] == "<command-1187203374921771>:3"
    assert root.message.splitlines()[-1].endswith("[order_id#401,region#402,amt#403,day#404] parquet")
    assert best_id(result) == "SPK-SQL-001"


IPYTHON7 = '''\
Py4JJavaError                             Traceback (most recent call last)
<command-3624582> in <module>
      1 df = spark.read.parquet("s3a://bucket/events")
----> 2 df.count()

/databricks/spark/python/pyspark/sql/dataframe.py in count(self)
    584         2
    585         """
--> 586         return int(self._jdf.count())
    587 
    588     @ignore_unicode_prefix

Py4JJavaError: An error occurred while calling o301.count.
: java.nio.file.AccessDeniedException: s3a://bucket/events: getFileStatus on s3a://bucket/events: com.amazonaws.services.s3.model.AmazonS3Exception: Forbidden (Service: Amazon S3; Status Code: 403; Error Code: 403 Forbidden)
\tat org.apache.hadoop.fs.s3a.S3AUtils.translateException(S3AUtils.java:255)
'''


def test_ipython7_frames_take_the_line_from_the_arrow():
    records = pytrace.parse(_lines(IPYTHON7))
    assert [r.frames for r in records] == [
        ["<command-3624582>:2 in <module>", "/databricks/spark/python/pyspark/sql/dataframe.py:586 in count"]
    ]
    result = analyze([_log(IPYTHON7)])
    assert result.root_cause.record.short_type == "AccessDeniedException"
    assert best_id(result) == "SPK-ENV-003"


JUPYTER = '''\
\x1b[0;31m---------------------------------------------------------------------------\x1b[0m
\x1b[0;31mpyspark.errors.exceptions.captured.AnalysisException\x1b[0m   Traceback (most recent call last)
Cell \x1b[0;32mIn[3], line 2\x1b[0m
\x1b[1;32m      1\x1b[0m df \x1b[38;5;241m=\x1b[39m spark\x1b[38;5;241m.\x1b[39mtable(\x1b[38;5;124m"\x1b[39m\x1b[38;5;124mmissing\x1b[39m\x1b[38;5;124m"\x1b[39m)
\x1b[0;32m----> 2\x1b[0m df\x1b[38;5;241m.\x1b[39mshow()

\x1b[0;31mpyspark.errors.exceptions.captured.AnalysisException\x1b[0m: [TABLE_OR_VIEW_NOT_FOUND] The table or view `missing` cannot be found. SQLSTATE: 42P01
'''


def test_jupyter_cell_frames_and_colour_codes():
    lines = _lines(JUPYTER)
    records = pytrace.parse(lines)
    assert len(records) == 1
    assert records[0].frames == ["In[3]:2"]
    assert records[0].message.startswith("[TABLE_OR_VIEW_NOT_FOUND]")
    # the qualified exception line after the blank line is not also a Java trace
    assert javatrace.parse(lines) == []


CHAINED = '''\
---------------------------------------------------------------------------
KeyError                                  Traceback (most recent call last)
File /Workspace/Repos/etl/config.py:12, in load(name)
     11 try:
---> 12     return SETTINGS[name]
     13 except KeyError:

KeyError: 'warehouse'

During handling of the above exception, another exception occurred:

---------------------------------------------------------------------------
ValueError                                Traceback (most recent call last)
File <command-99>:1
----> 1 load("warehouse")

File /Workspace/Repos/etl/config.py:14, in load(name)
     13 except KeyError:
---> 14     raise ValueError(f"no setting {name!r}")

ValueError: no setting 'warehouse'
'''


def test_chained_notebook_tracebacks_become_one_chain():
    records = pytrace.parse(_lines(CHAINED))
    assert len(records) == 1
    outer = records[0]
    assert (outer.short_type, outer.frames[0]) == ("ValueError", "<command-99>:1")
    assert outer.cause.short_type == "KeyError"
    assert outer.cause.frames == ["/Workspace/Repos/etl/config.py:12 in load"]


def test_truncated_notebook_output_is_not_a_traceback():
    text = "ValueError                                Traceback (most recent call last)\nFile <command-1>:1\n----> 1 f()\n"
    assert pytrace.parse(_lines(text)) == []
    text += "\nTypeError: a different error\n"
    assert pytrace.parse(_lines(text)) == []
