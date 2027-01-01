## spark-explain: Column cannot be resolved

**Root cause:** `` AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `amount` cannot be resolved. Did you mean one of the following? [`amt`, `region`, `order_id`, `day`]. SQLSTATE: 42703; ``  
at `examples/logs/databricks-missing-column.txt:26`  
error class `UNRESOLVED_COLUMN.WITH_SUGGESTION` (SQLSTATE `42703`)

<details><summary>Top frames</summary>

```text
<command-1187203374921771>:3
/databricks/spark/python/pyspark/instrumentation_utils.py:47 in _wrap_function.<locals>.wrapper
/databricks/spark/python/pyspark/errors/exceptions/captured.py:230 in capture_sql_exception.<locals>.deco
```

</details>

### SPK-SQL-001: Column cannot be resolved

_Category: schema_

The query uses a column, amount, that does not exist at the point where it is used. Spark checks every column reference before running anything, so this fails at once. Columns it found that look similar: `amt`, `region`, `order_id`, `day`.

**Likely causes**

- A typo, or different casing or spacing from the real column name.
- The column was renamed or dropped by an earlier select, withColumnRenamed or aggregation; after groupBy().agg() only the grouping columns and the aggregate aliases exist.
- The column belongs to the other DataFrame in a join, or to a DataFrame that is not part of this query.
- The source data changed - a field was removed or renamed in new files or in the table.

**What to try**

1. Print the schema just before the failing step (df.printSchema()) and compare it with the name in the error.
2. After an aggregation, give aggregates an alias (F.sum("amt").alias("amount")) and refer to that alias.
3. Quote names that contain dots, spaces or special characters with backticks, and use struct.field for nested fields.
4. If the source schema changes over time, read with an explicit schema or the mergeSchema option so missing columns become nulls.

**Read more:** [spark.apache.org/…/sql-error-conditions.html](https://spark.apache.org/docs/latest/sql-error-conditions.html) · [spark.apache.org/…/sql-ref-identifier.html](https://spark.apache.org/docs/latest/sql-ref-identifier.html)

<sub>spark-explain 0.2.0 · `examples/logs/databricks-missing-column.txt` · 29 lines</sub>
