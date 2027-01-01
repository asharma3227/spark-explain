import pytest

from spark_explain.errorclass import extract, parent_class
from spark_explain.ingest import parse_lines
from spark_explain.traces import find_exceptions


@pytest.mark.parametrize(
    "message, expected",
    [
        ("[UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `amount` "
         "cannot be resolved. Did you mean one of the following? [`amt`]. SQLSTATE: 42703;",
         ("UNRESOLVED_COLUMN.WITH_SUGGESTION", "42703")),
        ("[DIVIDE_BY_ZERO] Division by zero. Use `try_divide` to tolerate divisor being 0 and return NULL instead.",
         ("DIVIDE_BY_ZERO", None)),
        ("[_LEGACY_ERROR_TEMP_2011] Unexpected data type", ("_LEGACY_ERROR_TEMP_2011", None)),
        ("[FAILED_READ_FILE.NO_HINT] Encountered error while reading file s3://b/x.parquet. SQLSTATE: KD001",
         ("FAILED_READ_FILE.NO_HINT", "KD001")),
        ("[ERROR] not an error class", (None, None)),
        ("[main] INFO something", (None, None)),
        ("Job aborted. [CAST_INVALID_INPUT] only counts at the start", (None, None)),
        ("", (None, None)),
    ],
)
def test_extract(message, expected):
    assert extract(message) == expected


def test_parent_class():
    assert parent_class("UNRESOLVED_COLUMN.WITH_SUGGESTION") == "UNRESOLVED_COLUMN"
    assert parent_class("DIVIDE_BY_ZERO") == "DIVIDE_BY_ZERO"


def test_every_record_in_a_chain_is_annotated():
    text = """\
org.apache.spark.SparkException: [TASK_WRITE_FAILED] Task failed while writing rows to s3://b/out. SQLSTATE: 58030
\tat org.apache.spark.sql.errors.QueryExecutionErrors$.taskFailedWhileWritingRowsError(QueryExecutionErrors.scala:789)
Caused by: org.apache.spark.SparkArithmeticException: [DIVIDE_BY_ZERO] Division by zero. SQLSTATE: 22012
\tat org.apache.spark.sql.errors.QueryExecutionErrors$.divideByZeroError(QueryExecutionErrors.scala:203)
"""
    (top,) = find_exceptions(parse_lines("x.log", text.splitlines()).lines)
    assert [(r.error_class, r.sqlstate) for r in top.chain()] == [
        ("TASK_WRITE_FAILED", "58030"),
        ("DIVIDE_BY_ZERO", "22012"),
    ]
