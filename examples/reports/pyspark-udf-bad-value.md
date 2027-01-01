## spark-explain: unknown failure

**Root cause:** `ValueError: invalid literal for int() with base 10: 'n/a'`  
at `examples/logs/pyspark-udf-bad-value.log:24`, seen 2 times  
via `PythonException` → `ValueError`

<details><summary>Top frames</summary>

```text
/app/jobs/payments.py:14 in parse_amount
```

</details>

No catalog entry matches this failure yet. If you find the fix, please [add an entry](https://github.com/asharma3227/spark-explain/blob/main/CONTRIBUTING.md).

<sub>spark-explain 0.2.0 · `examples/logs/pyspark-udf-bad-value.log` · 27 lines</sub>
