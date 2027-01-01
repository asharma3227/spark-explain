"""The SQL entries match the messages of older Spark versions too, not just their own examples."""

import pytest

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import parse_lines
from spark_explain.matcher import MatchResult, explain


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def best(text, catalog):
    result = analyze([parse_lines("driver.log", text.splitlines())])
    return explain(result, catalog)[0].best


@pytest.mark.parametrize(
    "line, entry_id, values",
    [
        # Spark 3.3 and earlier: no error class.
        (
            "pyspark.sql.utils.AnalysisException: Table or view not found: sales.orderz; line 1 pos 14;",
            "SPK-SQL-006",
            {"table": "sales.orderz"},
        ),
        (
            "org.apache.spark.sql.AnalysisException: Path does not exist: hdfs://nn:8020/data/events/dt=2024-01-15",
            "SPK-SQL-007",
            {"path": "hdfs://nn:8020/data/events/dt=2024-01-15"},
        ),
        (
            "pyspark.sql.utils.AnalysisException: Unable to infer schema for CSV. It must be specified manually.",
            "SPK-SQL-008",
            {"format": "CSV"},
        ),
        # Spark 3.4 and later.
        (
            "org.apache.spark.sql.AnalysisException: [PATH_NOT_FOUND] Path does not exist: "
            "abfss://lake@acme.dfs.core.windows.net/raw/orders.parquet. SQLSTATE: 42K03",
            "SPK-SQL-007",
            {"path": "abfss://lake@acme.dfs.core.windows.net/raw/orders.parquet"},
        ),
        (
            "org.apache.spark.SparkArithmeticException: [CAST_OVERFLOW] The value 3000000000L of the type "
            '"BIGINT" cannot be cast to "INT" due to an overflow. Use `try_cast` to tolerate overflow and '
            'return NULL instead. If necessary set "spark.sql.ansi.enabled" to "false" to bypass this error. '
            "SQLSTATE: 22003",
            "SPK-SQL-010",
            {"type": "INT", "function": "try_cast"},
        ),
        (
            "org.apache.spark.SparkArithmeticException: [ARITHMETIC_OVERFLOW] long overflow. Use 'try_add' to "
            'tolerate overflow and return NULL instead. If necessary set "spark.sql.ansi.enabled" to "false" '
            "to bypass this error. SQLSTATE: 22003",
            "SPK-SQL-010",
            {"type": "long", "function": "try_add"},
        ),
    ],
)
def test_sql_entry_matches(line, entry_id, values, catalog):
    match = best(line, catalog)
    assert match.entry.id == entry_id
    for name, value in values.items():
        assert match.values[name] == value


def test_a_missing_column_is_not_a_missing_table(catalog):
    line = (
        "pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column "
        "or function parameter with name `order_total` cannot be resolved. Did you mean one of the following? "
        "[`total`, `order_id`]."
    )
    assert best(line, catalog).entry.id == "SPK-SQL-001"


def test_explanation_reads_with_and_without_values(catalog):
    match = best("pyspark.sql.utils.AnalysisException: Table or view not found: sales.orderz;", catalog)
    assert match.explanation.startswith("The query reads sales.orderz, which Spark could not find")
    entry = next(e for e in catalog.entries if e.id == "SPK-SQL-010")
    no_values = MatchResult(entry, finding=None, record=None, depth=0)
    assert "too large for its type (a numeric type)" in " ".join(no_values.explanation.split())
