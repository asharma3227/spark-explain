"""The data entries match each form of their message, and pull out the values they name."""

import pytest

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import parse_lines
from spark_explain.matcher import explain


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def best(text, catalog):
    result = analyze([parse_lines("executor.log", text.splitlines())])
    return explain(result, catalog)[0].best


@pytest.mark.parametrize(
    "line, entry_id, values",
    [
        (
            "org.apache.spark.SparkException: [FAILED_READ_FILE.PARQUET_COLUMN_DATA_TYPE_MISMATCH] Error while "
            "reading file s3://lake/orders/part-00001.parquet. Data type mismatches when reading Parquet column "
            '`amount`. Expected Spark type "DOUBLE", actual Parquet type "INT64". SQLSTATE: 42K0G',
            "SPK-DAT-001",
            {"column": "`amount`", "expected": "DOUBLE", "found": "INT64", "file": "s3://lake/orders/part-00001.parquet"},
        ),
        (
            "org.apache.spark.SparkException: Malformed records are detected in record parsing. Parse Mode: FAILFAST. "
            "To process malformed records as null result, try setting the option 'mode' as 'PERMISSIVE'.",
            "SPK-DAT-002",
            {"mode": "FAILFAST"},
        ),
        (
            "org.apache.spark.sql.delta.schema.InvariantViolationException: NOT NULL constraint violated for "
            "column: address.city.",
            "SPK-DAT-003",
            {"column": "address.city"},
        ),
        (
            "java.lang.RuntimeException: Duplicate map key country was found, please check the input data. If you "
            "want to remove the duplicated keys, you can set spark.sql.mapKeyDedupPolicy to LAST_WIN so that the "
            "key inserted at last takes precedence.",
            "SPK-DAT-004",
            {"key": "country"},
        ),
        (
            "pyspark.sql.utils.AnalysisException: Found duplicate column(s) in the data schema: `customer_id`",
            "SPK-DAT-005",
            {"column": "customer_id"},
        ),
    ],
)
def test_data_entry_matches(line, entry_id, values, catalog):
    match = best(line, catalog)
    assert match.entry.id == entry_id
    for name, value in values.items():
        assert match.values[name] == value


def test_a_bad_cast_is_not_a_malformed_record(catalog):
    line = (
        "org.apache.spark.SparkNumberFormatException: [CAST_INVALID_INPUT] The value 'n/a' of the type "
        '"STRING" cannot be cast to "INT" because it is malformed. SQLSTATE: 22018'
    )
    assert best(line, catalog).entry.id == "SPK-SQL-005"
