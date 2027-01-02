## spark-explain: Out of Java heap memory

**Root cause:** `java.lang.OutOfMemoryError: Java heap space`  
at `examples/logs/databricks-notebook-oom.txt:57`  
via `Py4JJavaError` → `SparkException` → `OutOfMemoryError`

<details><summary>Top frames</summary>

```text
java.base/java.util.Arrays.copyOf(Arrays.java:3537)
org.apache.spark.sql.catalyst.expressions.codegen.BufferHolder.grow(BufferHolder.java:80)
org.apache.spark.sql.execution.aggregate.HashAggregateExec.doExecute(HashAggregateExec.scala:96)
```

</details>

### SPK-MEM-001: Out of Java heap memory

_Category: memory_

A JVM ran out of heap. When the error comes from a task it is an executor that ran out, almost always because one task had to hold too much data at once; when it is thrown in the driver (thread "main", or during collect or broadcast) the driver itself ran out.

**Likely causes**

- One partition is much larger than the others (skewed keys), so the task that processes it needs far more memory.
- Too few shuffle partitions, so every task processes a large slice of the data.
- collect(), toPandas() or a broadcast join pulls a large result into the driver.
- Aggregations such as collect_list, collect_set or groupByKey keep every value of a group in memory.

**What to try**

1. Open the failed stage in the Spark UI. If one task reads far more shuffle data than the median, fix the skew first (spark.sql.adaptive.skewJoin.enabled=true, salt the hot key, or filter out null keys before the join).
2. Use more, smaller partitions (raise spark.sql.shuffle.partitions, or lower spark.sql.adaptive.advisoryPartitionSizeInBytes) so each task holds less data.
3. Give each task more memory with spark.executor.memory, or lower spark.executor.cores so fewer tasks share one executor heap.
4. If the error is in the driver, avoid collect() and toPandas() on large data (write it out instead), or raise spark.driver.memory.

**Read more:** [spark.apache.org/…/tuning.html#memory-management-overview](https://spark.apache.org/docs/latest/tuning.html#memory-management-overview) · [spark.apache.org/…/sql-performance-tuning.html#adaptive-query-execution](https://spark.apache.org/docs/latest/sql-performance-tuning.html#adaptive-query-execution)

### Other findings

| Finding | Where | Known issue |
| --- | --- | --- |
| Task 37 in stage 12.0 failed 4 times | `examples/logs/databricks-notebook-oom.txt:47` |  |

<sub>spark-explain 1.0.0 · `examples/logs/databricks-notebook-oom.txt` · 60 lines</sub>
