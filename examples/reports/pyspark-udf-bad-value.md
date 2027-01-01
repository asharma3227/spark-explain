## spark-explain: Your Python function raised an error on an executor

**Root cause:** `ValueError: invalid literal for int() with base 10: 'n/a'`  
at `examples/logs/pyspark-udf-bad-value.log:24`, seen 2 times  
via `PythonException` → `ValueError`

<details><summary>Top frames</summary>

```text
/app/jobs/payments.py:14 in parse_amount
```

</details>

### SPK-PY-006: Your Python function raised an error on an executor

_Category: python_

A Python function you gave Spark - a UDF, a pandas UDF, or a function passed to map, foreach or applyInPandas - raised ValueError: invalid literal for int() with base 10: 'n/a' while an executor ran it on some row or batch. Spark cannot skip the row, so the task failed, and after its retries the job. The traceback from the worker ends in your code at the line that failed.

**Likely causes**

- A value the code did not expect - a null, an empty string, a wrong type, a malformed field - in some rows only, so the job ran fine on test data.
- A bug in the function that only shows on executors, such as depending on a file, variable or environment that exists only on the driver.

**What to try**

1. Read the last frames of the worker traceback to find the line, then make the function handle the bad input - check for None, catch the exception and return None or a default.
2. Find the rows that fail by running the same logic on a sample with a try/except that records the input, or with df.filter() on the suspect values.
3. Where a built-in function can do the same work (to_date, regexp_extract, when/otherwise, try_cast), use it instead of a UDF - it is faster and handles nulls.

**Read more:** [spark.apache.org/…/debugging.html](https://spark.apache.org/docs/latest/api/python/development/debugging.html) · [spark.apache.org/…/udfandudtf.html](https://spark.apache.org/docs/latest/api/python/user_guide/udfandudtf.html)

<sub>spark-explain 0.2.0 · `examples/logs/pyspark-udf-bad-value.log` · 27 lines</sub>
