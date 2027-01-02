# Catalog reference

All 47 entries of the built-in catalog, grouped by category. This page is generated
from `src/spark_explain/catalog/entries/` by `spark-explain catalog docs -o docs/catalog.md`;
edit the entries, not this page. Text in the form `<name>` is filled from the log.

| Category | Entries |
| --- | --- |
| memory | [SPK-MEM-001](#spk-mem-001-out-of-java-heap-memory), [SPK-MEM-002](#spk-mem-002-jvm-spent-almost-all-its-time-in-garbage-collection), [SPK-MEM-003](#spk-mem-003-container-killed-by-yarn-for-exceeding-its-memory-limit), [SPK-MEM-004](#spk-mem-004-executor-killed-with-exit-code-137-out-of-memory), [SPK-MEM-005](#spk-mem-005-result-sent-to-the-driver-is-larger-than-sparkdrivermaxresultsize), [SPK-MEM-006](#spk-mem-006-a-row-block-or-shuffle-frame-went-over-the-2-gb-limit) |
| shuffle | [SPK-SHF-001](#spk-shf-001-shuffle-fetch-failed), [SPK-SHF-002](#spk-shf-002-shuffle-output-lost-with-its-executor), [SPK-SHF-003](#spk-shf-003-local-disk-full-while-spilling-or-shuffling) |
| serialization | [SPK-PY-004](#spk-py-004-a-python-function-captures-something-that-cannot-be-pickled), [SPK-SER-001](#spk-ser-001-kryo-serialization-buffer-too-small), [SPK-SER-002](#spk-ser-002-task-not-serializable) |
| schema | [SPK-DAT-001](#spk-dat-001-parquet-column-type-differs-from-the-schema-being-read), [SPK-DAT-005](#spk-dat-005-two-columns-with-the-same-name), [SPK-SQL-001](#spk-sql-001-column-cannot-be-resolved), [SPK-SQL-002](#spk-sql-002-ambiguous-column-reference-after-a-join), [SPK-SQL-003](#spk-sql-003-schema-of-the-data-does-not-match-the-delta-table), [SPK-SQL-006](#spk-sql-006-table-or-view-not-found) |
| data | [SPK-DAT-002](#spk-dat-002-malformed-csv-or-json-record-in-failfast-mode), [SPK-DAT-003](#spk-dat-003-null-written-to-a-not-null-column), [SPK-DAT-004](#spk-dat-004-duplicate-key-while-building-a-map), [SPK-SQL-004](#spk-sql-004-date-or-timestamp-pattern-behaves-differently-since-spark-30), [SPK-SQL-005](#spk-sql-005-value-cannot-be-cast-to-the-target-type-ansi-mode), [SPK-SQL-009](#spk-sql-009-division-by-zero-ansi-mode), [SPK-SQL-010](#spk-sql-010-number-too-large-for-its-type-ansi-overflow) |
| dependency | [SPK-ENV-001](#spk-env-001-class-not-found-on-the-driver-or-executors), [SPK-ENV-002](#spk-env-002-library-version-conflict-method-or-field-missing-at-runtime), [SPK-PY-002](#spk-py-002-python-version-on-the-executors-differs-from-the-driver), [SPK-PY-003](#spk-py-003-python-module-not-installed-where-the-code-runs) |
| storage | [SPK-DLT-001](#spk-dlt-001-path-or-table-is-not-a-delta-table), [SPK-DLT-002](#spk-dlt-002-files-the-query-was-reading-were-changed-or-removed), [SPK-ENV-005](#spk-env-005-delta-write-conflicted-with-a-concurrent-transaction), [SPK-SQL-007](#spk-sql-007-input-path-does-not-exist), [SPK-SQL-008](#spk-sql-008-schema-cannot-be-inferred-because-there-is-no-data-to-read) |
| permissions | [SPK-ENV-003](#spk-env-003-access-denied-by-s3-403) |
| python | [SPK-PY-001](#spk-py-001-python-worker-crashed), [SPK-PY-005](#spk-py-005-python-lost-its-connection-to-the-spark-driver-jvm), [SPK-PY-006](#spk-py-006-your-python-function-raised-an-error-on-an-executor) |
| streaming | [SPK-STR-001](#spk-str-001-kafka-data-the-stream-still-needed-is-gone), [SPK-STR-002](#spk-str-002-two-streaming-queries-share-one-checkpoint), [SPK-STR-003](#spk-str-003-a-delta-table-read-as-a-stream-was-updated-or-deleted-from) |
| cluster | [SPK-CLU-001](#spk-clu-001-job-never-got-any-executors), [SPK-CLU-002](#spk-clu-002-executor-removed-after-its-heartbeats-stopped), [SPK-CLU-003](#spk-clu-003-timed-out-waiting-for-a-result-futures-timed-out), [SPK-ENV-004](#spk-env-004-too-many-open-files) |
| performance | [SPK-BRD-001](#spk-brd-001-broadcast-join-timed-out) |
| code | [SPK-JVM-001](#spk-jvm-001-stack-overflow-from-a-very-deep-query-plan-or-lineage) |

## Memory

### SPK-MEM-001: Out of Java heap memory

Matches when: exception `java.lang.OutOfMemoryError`, and message matches `Java heap space`.

A JVM ran out of heap. When the error comes from a task it is an executor that ran out, almost always because one task had to hold too much data at once; when it is thrown in the driver (thread "main", or during collect or broadcast) the driver itself ran out.

**Likely causes**

- One partition is much larger than the others (skewed keys), so the task that processes it needs far more memory.
- Too few shuffle partitions, so every task processes a large slice of the data.
- collect(), toPandas() or a broadcast join pulls a large result into the driver.
- Aggregations such as collect\_list, collect\_set or groupByKey keep every value of a group in memory.

**Fixes**

1. Open the failed stage in the Spark UI. If one task reads far more shuffle data than the median, fix the skew first (spark.sql.adaptive.skewJoin.enabled=true, salt the hot key, or filter out null keys before the join).
2. Use more, smaller partitions (raise spark.sql.shuffle.partitions, or lower spark.sql.adaptive.advisoryPartitionSizeInBytes) so each task holds less data.
3. Give each task more memory with spark.executor.memory, or lower spark.executor.cores so fewer tasks share one executor heap.
4. If the error is in the driver, avoid collect() and toPandas() on large data (write it out instead), or raise spark.driver.memory.

**Docs:** <https://spark.apache.org/docs/latest/tuning.html#memory-management-overview>, <https://spark.apache.org/docs/latest/sql-performance-tuning.html#adaptive-query-execution>

### SPK-MEM-002: JVM spent almost all its time in garbage collection

Matches when: exception `java.lang.OutOfMemoryError`, and message matches `GC overhead limit exceeded`.

The JVM gave up because it was spending more than 98% of its time in garbage collection while freeing less than 2% of the heap. The heap is effectively full of live objects: the task holds too much data at once, or the executor runs too many tasks for the memory it has.

**Likely causes**

- Skewed partitions or too few shuffle partitions, so single tasks hold very large amounts of data.
- Many concurrent tasks per executor (spark.executor.cores) sharing a heap that is too small.
- Large cached datasets or broadcast tables taking most of the heap.
- Row-by-row code that builds big in-memory collections (collect\_list, groupByKey, Python UDF batches).

**Fixes**

1. Check the failed stage in the Spark UI for one task with much more input than the median; fix the skew or raise spark.sql.shuffle.partitions.
2. Raise spark.executor.memory, or lower spark.executor.cores so fewer tasks share each heap.
3. Unpersist cached DataFrames you no longer need, and keep broadcast tables small (spark.sql.autoBroadcastJoinThreshold).
4. Prefer built-in aggregate functions over groupByKey or collect\_list of whole groups.

**Docs:** <https://spark.apache.org/docs/latest/tuning.html#garbage-collection-tuning>, <https://spark.apache.org/docs/latest/tuning.html#memory-management-overview>

### SPK-MEM-003: Container killed by YARN for exceeding its memory limit

Matches when: message matches `Container killed by YARN for exceeding` or `beyond the '(?:PHYSICAL|VIRTUAL)' memory limit`.

YARN stopped an executor because the whole container used &lt;used> of its &lt;limit> &lt;kind> memory limit. The container limit is the executor heap plus the memory overhead; memory outside the heap (Python workers, Arrow and netty buffers, off-heap memory, thread stacks) counts against the overhead, so this usually means the overhead is too small, not the heap.

**Likely causes**

- PySpark, pandas UDFs or Arrow use memory outside the JVM heap, all charged to spark.executor.memoryOverhead.
- The default overhead (10% of executor memory, at least 384 MB) is too small for the job.
- Large shuffles or many concurrent tasks use a lot of netty and direct buffer memory.
- For virtual memory, the NodeManager's vmem check is too strict for the JVM's address space reservations.

**Fixes**

1. Raise spark.executor.memoryOverhead (for example to 2g or 20-30% of spark.executor.memory), or spark.executor.memoryOverheadFactor on Spark 3.3 and later.
2. For PySpark jobs, set spark.executor.pyspark.memory to cap Python worker memory, and keep pandas UDF batches small (spark.sql.execution.arrow.maxRecordsPerBatch).
3. Lower spark.executor.cores so fewer tasks run in one container at the same time.
4. If the limit is virtual memory, ask the cluster admins to raise yarn.nodemanager.vmem-pmem-ratio or disable yarn.nodemanager.vmem-check-enabled.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#application-properties>, <https://spark.apache.org/docs/latest/running-on-yarn.html>

### SPK-MEM-004: Executor killed with exit code 137 (out of memory)

Matches when: message matches `(?i)exit(?:ed)?(?: with)?(?: a)?(?: non-zero)? (?:exit )?(?:code|status)[:=]?\s*137\b`.

Exit code 137 means the process was killed with SIGKILL. On Kubernetes and in Docker this is almost always the kernel OOM killer: the container used more memory than its limit, which is the executor heap plus the memory overhead. Nothing is logged by Spark itself because the process is killed outright.

**Likely causes**

- Memory outside the JVM heap (Python workers, Arrow buffers, off-heap memory) is larger than spark.executor.memoryOverhead allows for.
- The pod's memory limit is smaller than spark.executor.memory plus the overhead, or other processes in the pod use memory.
- A node under memory pressure evicting pods, or an operator killing the pod.

**Fixes**

1. Raise spark.executor.memoryOverhead (or spark.kubernetes.memoryOverheadFactor / spark.executor.memoryOverheadFactor).
2. For PySpark, cap Python memory with spark.executor.pyspark.memory and keep pandas UDF batches small.
3. Check the pod events (kubectl describe pod) for OOMKilled, and make sure the pod limit matches what Spark requests.
4. Lower spark.executor.cores so fewer tasks share the container's memory.

**Docs:** <https://spark.apache.org/docs/latest/running-on-kubernetes.html>, <https://spark.apache.org/docs/latest/configuration.html#application-properties>

### SPK-MEM-005: Result sent to the driver is larger than spark.driver.maxResultSize

Matches when: message matches `Total size of serialized results of \d+ tasks .* is bigger than (?:spark\.driver\.)?maxResultSize`.

An action sent the results of &lt;tasks> tasks, &lt;size> in total, back to the driver, more than the &lt;limit> allowed by spark.driver.maxResultSize. The limit protects the driver from running out of memory; raising it only helps if the driver really can hold the result.

**Likely causes**

- collect(), toPandas() or take() on a large DataFrame.
- A broadcast join whose small side is not small, since the driver collects it first.
- Many partitions each returning a little data (accumulators, task results), adding up.

**Fixes**

1. Write large results to storage instead of collecting them, or collect an aggregate or a limited sample.
2. If a broadcast join is the cause, lower spark.sql.autoBroadcastJoinThreshold or remove the broadcast hint.
3. If the driver has enough memory for the result, raise spark.driver.maxResultSize (and spark.driver.memory with it); 0 means unlimited and is risky.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#application-properties>

### SPK-MEM-006: A row, block or shuffle frame went over the 2 GB limit

Matches when: message matches `Cannot grow BufferHolder by size \d+ because the size after growing exceeds size limitation` or `Size exceeds Integer\.MAX_VALUE` or `Too large frame: \d+`.

Spark stores a single row, a cached block and a shuffle frame in a Java array, which cannot be larger than 2 GB. One of them grew past that limit. The usual reason is a single very large value (an array built by collect\_list, a huge string or binary column) or a partition that is far too large.

**Likely causes**

- collect\_list, collect\_set or array functions building one enormous array per group.
- Very few, very large partitions, so a cached or shuffled block is over 2 GB.
- A skewed key sending a large share of the data to one partition.

**Fixes**

1. Use more partitions (repartition, or raise spark.sql.shuffle.partitions) so no block comes near 2 GB.
2. Avoid building huge arrays per row; aggregate further, or keep the data in rows instead of one array.
3. Fix skewed keys (salting, spark.sql.adaptive.skewJoin.enabled) so one partition does not get most of the data.

**Docs:** <https://spark.apache.org/docs/latest/sql-performance-tuning.html>, <https://spark.apache.org/docs/latest/tuning.html#level-of-parallelism>

## Shuffle

### SPK-SHF-001: Shuffle fetch failed

Matches when: exception `org.apache.spark.shuffle.FetchFailedException`.

A task could not read shuffle data written by an earlier stage. Shuffle files live on the executor (or shuffle service) that wrote them, so when that executor dies, is decommissioned or stops answering, every task that needs its blocks fails with a fetch failure and Spark has to rerun the earlier stage. It is usually a symptom: the real question is why the executor went away.

**Likely causes**

- The executor that wrote the shuffle files was lost, often killed for using too much memory; look for container kills or exit code 137 earlier in the log.
- Long garbage collection pauses or an overloaded node make the executor too slow to serve blocks before the timeout.
- Very large shuffle blocks (few partitions or skewed keys) that time out or exhaust memory while being transferred.
- Dynamic allocation removing executors without an external shuffle service to keep their files.

**Fixes**

1. Search the log for an earlier lost executor or container kill and fix that first; the fetch failure is the consequence.
2. Use more shuffle partitions (spark.sql.shuffle.partitions) or fix skewed keys so each block is smaller.
3. Give the fetch more room with spark.network.timeout (for example 300s), spark.shuffle.io.maxRetries and spark.shuffle.io.retryWait.
4. Keep shuffle files when executors go away - enable spark.shuffle.service.enabled on YARN, or spark.decommission.enabled with spark.storage.decommission.shuffleBlocks.enabled on Kubernetes.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#shuffle-behavior>, <https://spark.apache.org/docs/latest/job-scheduling.html#configuration-and-setup>

### SPK-SHF-002: Shuffle output lost with its executor

Matches when: exception `org.apache.spark.shuffle.MetadataFetchFailedException`, and message matches `Missing an output location for shuffle`.

The driver no longer knows where the map output of shuffle &lt;shuffle> is, because the executor that produced it was lost. Tasks of the next stage cannot start reading, so Spark reruns the earlier stage; if executors keep dying the job eventually fails.

**Likely causes**

- Executors are being killed (out of memory, container limits, spot instance reclaim, preemption) while the job runs.
- Dynamic allocation released executors whose shuffle files were still needed and there is no shuffle service.

**Fixes**

1. Look for lost executors, container kills or exit codes earlier in the log and fix why they die, usually memory (spark.executor.memoryOverhead) or spot interruptions.
2. Enable the external shuffle service (spark.shuffle.service.enabled) or shuffle block migration on decommission (spark.storage.decommission.shuffleBlocks.enabled).
3. Reduce memory pressure per executor with more shuffle partitions or fewer cores per executor.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#shuffle-behavior>, <https://spark.apache.org/docs/latest/job-scheduling.html#graceful-decommission-of-executors>

### SPK-SHF-003: Local disk full while spilling or shuffling

Matches when: message matches `No space left on device`.

An executor or the driver ran out of local disk space. Spark writes shuffle files, spills from sorts and aggregations, and cached blocks that do not fit in memory to its local directories (spark.local.dir, or the volumes YARN and Kubernetes give it); one of those filled up.

**Likely causes**

- A large shuffle or spill, often from skewed keys or a cross join, writing more data than the local disks hold.
- Local directories on a small root volume or /tmp instead of the large data disks.
- Disk caching (MEMORY\_AND\_DISK, DISK\_ONLY) of large datasets.
- Leftover files from earlier jobs on long-running nodes.

**Fixes**

1. Point spark.local.dir (SPARK\_LOCAL\_DIRS, or spark.kubernetes.local.dirs / emptyDir volumes on Kubernetes) at large volumes, or use nodes with bigger local disks.
2. Reduce what is shuffled - filter and select columns early, fix skewed keys, avoid accidental cross joins.
3. Spread the work over more executors so each writes less, and unpersist cached data you no longer need.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#application-properties>, <https://spark.apache.org/docs/latest/running-on-kubernetes.html#local-storage>

## Serialization

### SPK-PY-004: A Python function captures something that cannot be pickled

Matches when: exception `RuntimeError` or `PicklingError` or `PySparkRuntimeError` or `PySparkPicklingError` or `PythonException`, and message matches `SPARK-5063` or `CONTEXT_ONLY_VALID_ON_DRIVER` or `Could not serialize object` or `cannot pickle`.

Spark pickles every function you pass to it (a UDF, a map or foreachPartition function) together with everything the function refers to, and sends it to the executors. Something it refers to cannot be pickled - here an object - or is the SparkContext or SparkSession, which only exists on the driver.

**Likely causes**

- The function uses spark, sc or a DataFrame - for example a lookup with spark.sql() or df.filter() inside a UDF or map.
- The function refers to a database connection, HTTP client, lock, file handle or logger created on the driver, often through self in a class method.
- The function refers to a large object or a module-level global that holds one of the above.

**Fixes**

1. Replace lookups on DataFrames inside a function with a join, or broadcast a small lookup table as a dict (spark.sparkContext.broadcast) and read it in the function.
2. Create connections and clients inside the function, once per partition with mapPartitions or foreachPartition, not on the driver.
3. Make the function a plain top-level function that only refers to simple values, instead of a method that drags self along.

**Docs:** <https://spark.apache.org/docs/latest/rdd-programming-guide.html#passing-functions-to-spark>, <https://spark.apache.org/docs/latest/rdd-programming-guide.html#broadcast-variables>

### SPK-SER-001: Kryo serialization buffer too small

Matches when: message matches `Kryo serialization failed: Buffer overflow` or `^Buffer overflow\. Available: \d+, required: \d+`.

Spark's Kryo serializer needed a bigger buffer than spark.kryoserializer.buffer.max allows to serialize one object (it needed &lt;required> more bytes). This happens with very large rows, large objects captured in closures, or big broadcast values.

**Likely causes**

- Single rows or objects larger than the maximum buffer (64 MB by default), such as huge arrays or maps.
- Large objects captured in a UDF closure or broadcast with sc.broadcast.

**Fixes**

1. Raise spark.kryoserializer.buffer.max (for example 512m; the maximum is 2047m).
2. Avoid serializing very large single objects - split big collections into rows, and load large lookup data from storage instead of capturing it in a closure.

**Docs:** <https://spark.apache.org/docs/latest/tuning.html#data-serialization>, <https://spark.apache.org/docs/latest/configuration.html#compression-and-serialization>

### SPK-SER-002: Task not serializable

Matches when: message matches `^Task not serializable`.

Spark serializes the functions you pass to map, filter, foreach or a UDF and sends them to the executors. One of them refers to an object of class a class that cannot be serialized, so the job never started. The "Serialization stack" below the error shows the path from the function to that object - here through the field that holds it.

**Likely causes**

- A client or connection created on the driver - a database connection, HTTP client or logger - is used inside the function.
- The function uses a field or method of the class it is written in, so the whole enclosing object (this) is captured.
- SparkContext or SparkSession is referenced inside code that runs on executors.
- A helper class used in the function does not implement Serializable.

**Fixes**

1. Create clients and connections on the executors, once per partition, inside mapPartitions or foreachPartition.
2. Copy the fields the function needs into local values before it, so the function does not capture the enclosing object.
3. Make small helper classes Serializable (Scala case classes are), and mark fields that must not travel as @transient lazy val.
4. Do not use SparkContext or SparkSession inside functions that run on executors; do that work on the driver.

**Docs:** <https://spark.apache.org/docs/latest/rdd-programming-guide.html#passing-functions-to-spark>, <https://spark.apache.org/docs/latest/tuning.html#data-serialization>

## Schema

### SPK-DAT-001: Parquet column type differs from the schema being read

Matches when: message matches `Parquet column cannot be converted` or `Data type mismatches when reading Parquet column`.

Spark expected column a column to be one type, but a Parquet file stores it as another type. The schema Spark reads with - from the table, a schema you passed, or the first files it looked at - does not match every file, so the read fails on the first file that disagrees: see the file named in the error.

**Likely causes**

- The column's type changed over time (INT to BIGINT, FLOAT to DOUBLE, a DECIMAL's precision) and older files were never rewritten.
- Two writers, or two versions of one job, wrote the same folder with different types.
- The table's schema in the metastore was altered without rewriting the data.
- A schema passed to the reader does not match what is in the files.

**Fixes**

1. Read the file named in the error on its own and print its schema (spark.read.parquet(path).printSchema()) to see which partitions have the old type.
2. Rewrite those partitions with the type the table expects, casting the column as you write.
3. Until then, read the old and new partitions separately, cast the column to one type, and union them.
4. Turning off spark.sql.parquet.enableVectorizedReader lets the slower row-based reader handle some widening conversions; treat it as a stopgap, not a fix.

**Docs:** <https://spark.apache.org/docs/latest/sql-data-sources-parquet.html>, <https://spark.apache.org/docs/latest/sql-error-conditions.html>

### SPK-DAT-005: Two columns with the same name

Matches when: exception `AnalysisException`, and message matches `^\[COLUMN_ALREADY_EXISTS\]` or `Found duplicate column\(s\)`.

The data has two columns named the same name. A table or file cannot store two columns with one name, so Spark refuses to write (or read) it. With spark.sql.caseSensitive=false (the default), names that differ only in case count as the same name.

**Likely causes**

- A join on a condition (df1.id == df2.id) keeps the key from both sides, and the result is written or selected with \*.
- Both inputs to a join have other columns with the same name, such as updated\_at or source.
- A rename or withColumn gave a column a name another column already has.
- A CSV header or JSON data repeats a name, or has two names that differ only in case.

**Fixes**

1. Join on the column names instead of a condition (df1.join(df2, ["id"])) so the key appears once.
2. Drop or rename the duplicate from one side before the join, or select the columns you need with aliases.
3. Rename clashing headers when reading files, or pass an explicit schema.
4. For names that differ only in case, rename one of them; turning on spark.sql.caseSensitive affects the whole job.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/sql-ref-syntax-qry-select-join.html>

### SPK-SQL-001: Column cannot be resolved

Matches when: exception `AnalysisException`, and message matches `^\[UNRESOLVED_COLUMN` or `^\[MISSING_COLUMN\]` or `cannot resolve '` or `Column '[^']+' does not exist`.

The query uses a column, named in the error, that does not exist at the point where it is used. Spark checks every column reference before running anything, so this fails at once. Columns it found that look similar: none listed.

**Likely causes**

- A typo, or different casing or spacing from the real column name.
- The column was renamed or dropped by an earlier select, withColumnRenamed or aggregation; after groupBy().agg() only the grouping columns and the aggregate aliases exist.
- The column belongs to the other DataFrame in a join, or to a DataFrame that is not part of this query.
- The source data changed - a field was removed or renamed in new files or in the table.

**Fixes**

1. Print the schema just before the failing step (df.printSchema()) and compare it with the name in the error.
2. After an aggregation, give aggregates an alias (F.sum("amt").alias("amount")) and refer to that alias.
3. Quote names that contain dots, spaces or special characters with backticks, and use struct.field for nested fields.
4. If the source schema changes over time, read with an explicit schema or the mergeSchema option so missing columns become nulls.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/sql-ref-identifier.html>

### SPK-SQL-002: Ambiguous column reference after a join

Matches when: exception `AnalysisException`, and message matches `^\[AMBIGUOUS_REFERENCE\]` or `Reference '[^']+' is ambiguous`.

The name in the error matches more than one column, usually because both sides of a join have a column with that name, and Spark cannot tell which one is meant. It could be: any of the joined inputs.

**Likely causes**

- Joining two DataFrames that share a column name with a condition like df1.id == df2.id, then selecting "id".
- A self-join, or joining two DataFrames derived from the same source.
- Columns with the same name created on both sides by earlier transformations.

**Fixes**

1. Join on the column name (df1.join(df2, "id") or on=["id"]) so the result has a single id column.
2. Give each side an alias (df1.alias("o"), df2.alias("c")) and refer to o.id and c.id.
3. Rename or drop the duplicate column on one side before the join.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/api/python/reference/pyspark.sql/api/pyspark.sql.DataFrame.join.html>

### SPK-SQL-003: Schema of the data does not match the Delta table

Matches when: exception `AnalysisException`, and message matches `A schema mismatch detected when writing to the Delta table`.

The DataFrame being written has a different schema from the Delta table: new columns, missing columns, or different types. Delta rejects the write to protect the table's schema unless schema evolution is asked for explicitly. The error message lists both schemas.

**Likely causes**

- The source gained new columns that the table does not have yet.
- A column changed type (for example int to long, or string to timestamp) upstream.
- A job overwrites the table with a DataFrame of a different shape.

**Fixes**

1. To add new columns to the table, write with .option("mergeSchema", "true"); for MERGE INTO, set spark.databricks.delta.schema.autoMerge.enabled=true.
2. To replace the schema on purpose, use mode("overwrite") with .option("overwriteSchema", "true").
3. If the change is not intended, cast or select columns to match the table schema before writing.

**Docs:** <https://docs.delta.io/latest/delta-batch.html#schema-validation>, <https://docs.delta.io/latest/delta-batch.html#automatic-schema-update>

### SPK-SQL-006: Table or view not found

Matches when: exception `AnalysisException`, and message matches `^\[TABLE_OR_VIEW_NOT_FOUND\]` or `^Table or view not found:`.

The query reads a table or view, which Spark could not find in the current catalog and schema. Names are looked up when the query is analysed, before any data is read, so nothing ran.

**Likely causes**

- A typo in the table, schema or catalog name, or a name that differs only in quoting or case on a case-sensitive catalog.
- The name is not qualified and the session's current schema is not the one the table lives in (Spark uses `default` unless told otherwise).
- The table exists in another environment or metastore, was dropped, or is created by a job that has not run yet.
- A temporary view was registered in a different SparkSession, or after this query ran.

**Fixes**

1. Qualify the name fully (catalog.schema.table) and check it with SHOW TABLES IN catalog.schema, or spark.catalog.tableExists("catalog.schema.table").
2. Set the schema for the session with USE schema (or spark.catalog.setCurrentDatabase) before running unqualified queries.
3. Make the job that creates the table run first, or guard the read with spark.catalog.tableExists().
4. For temporary views, register them in the same SparkSession, or use a global temporary view (global\_temp.name) to share them.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/sql-ref-syntax-aux-show-tables.html>

## Data

### SPK-DAT-002: Malformed CSV or JSON record in FAILFAST mode

Matches when: message matches `^\[MALFORMED_RECORD_IN_PARSING` or `Malformed records are detected in record parsing`.

The CSV or JSON reader met a record it could not parse with the schema it was given, and the read is in FAILFAST mode, which stops the job at the first bad record instead of returning NULLs for it.

**Likely causes**

- The schema does not match the data - a column of the wrong type, or CSV columns in a different order from the schema.
- JSON records that span several lines, read without multiLine=true.
- CSV values with embedded newlines, quotes or delimiters, read without the right multiLine, quote or escape options.
- The wrong delimiter or encoding, a repeated header row in the middle of a file, or a truncated file.

**Fixes**

1. Find the bad records - read with mode PERMISSIVE and a \_corrupt\_record string column in the schema (columnNameOfCorruptRecord), then look at the rows where it is not NULL.
2. Set the reader options the files need - multiLine, quote, escape, sep, encoding - and check them on a sample.
3. Fix the schema to match the data, or read everything as strings first and cast with try\_cast.
4. Keep FAILFAST if bad input must stop the pipeline, but send the bad records somewhere you can inspect them (badRecordsPath on Databricks).

**Docs:** <https://spark.apache.org/docs/latest/sql-data-sources-csv.html>, <https://spark.apache.org/docs/latest/sql-data-sources-json.html>

### SPK-DAT-003: NULL written to a NOT NULL column

Matches when: message matches `NOT NULL constraint violated for column` or `^\[DELTA_NOT_NULL_CONSTRAINT_VIOLATED\]`.

The write put a NULL into a column, which the table declares NOT NULL. The table checks the constraint on every row, so the whole write failed and nothing from it was committed.

**Likely causes**

- Source rows with a missing value - new NULLs upstream, or a parse in PERMISSIVE mode or a try\_cast that turned bad values into NULL.
- An outer join that left the column NULL for rows without a match.
- The column was renamed or dropped upstream, so it arrives empty.
- The write does not select the column at all, so it is filled with NULL.

**Fixes**

1. Count the offending rows before writing (df.filter(df["col"].isNull()).count()) and find where they come from.
2. Fill a default with coalesce, or send the rows to a quarantine table instead of the main write.
3. Check join types and keys if the NULLs come from an outer join.
4. If NULL is now a valid value, drop the constraint - ALTER TABLE t ALTER COLUMN c DROP NOT NULL.

**Docs:** <https://docs.delta.io/latest/delta-constraints.html>

### SPK-DAT-004: Duplicate key while building a map

Matches when: message matches `^\[DUPLICATED_MAP_KEY\]` or `Duplicate map key .+ was found`.

A map was built from data that has the key one key more than once. By default (spark.sql.mapKeyDedupPolicy=EXCEPTION) Spark refuses to pick one of the values for you.

**Likely causes**

- map\_from\_arrays, map\_from\_entries, str\_to\_map or map() built from rows that repeat a key.
- A join or explode upstream that duplicates the rows collected into the map.
- JSON objects with a repeated key read into a MapType column.

**Fixes**

1. Remove the duplicates before building the map - aggregate by key first and keep the value you want (first, last, max).
2. Find the rows with repeats by comparing size(array\_distinct(keys)) with size(keys).
3. If the last value should win, set spark.sql.mapKeyDedupPolicy=LAST\_WIN; make sure that is really the value you want.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/configuration.html#runtime-sql-configuration>

### SPK-SQL-004: Date or timestamp pattern behaves differently since Spark 3.0

Matches when: message matches `^\[INCONSISTENT_BEHAVIOR_CROSS_VERSION\.(?:PARSE_DATETIME_BY_NEW_PARSER|DATETIME_PATTERN_RECOGNITION)` or `Fail to parse '.*' in the new parser` or `Fail to recognize '.*' pattern in the DateTimeFormatter`.

Spark 3 parses dates and timestamps with a stricter parser than Spark 2. Here it could not handle a datetime value or pattern used by the query, which the old parser accepted, so Spark stops instead of silently changing results.

**Likely causes**

- Patterns that mean something else now, such as YYYY (week-based year) instead of yyyy, or DD (day of year) instead of dd.
- Values with single-digit months or days (2024-1-5) parsed with a two-digit pattern like yyyy-MM-dd.
- Values with extra text or a different format in some rows.

**Fixes**

1. Fix the pattern for the new parser - yyyy for year, dd for day of month, and single letters (yyyy-M-d) when values have no leading zeros.
2. Set spark.sql.legacy.timeParserPolicy=CORRECTED to treat unparseable values as NULL with the new parser, or LEGACY to get the Spark 2 behaviour while you migrate.
3. Use try\_to\_timestamp (Spark 3.5 and later) to get NULL for bad values, and check how many rows come back NULL.

**Docs:** <https://spark.apache.org/docs/latest/sql-ref-datetime-pattern.html>, <https://spark.apache.org/docs/latest/sql-migration-guide.html>

### SPK-SQL-005: Value cannot be cast to the target type (ANSI mode)

Matches when: error class `CAST_INVALID_INPUT`.

A cast of a value from its type to the target type failed because the value is malformed. With ANSI mode on (the default since Spark 4.0, and on many platforms earlier) a bad cast raises an error instead of quietly returning NULL.

**Likely causes**

- Placeholder values such as 'n/a', '-', '' or 'null' in a numeric or date column.
- Numbers with thousands separators, currency symbols or extra spaces.
- A column whose format changed upstream.

**Fixes**

1. Use try\_cast (or try\_to\_number, try\_to\_timestamp) to get NULL for malformed values, then decide what to do with those rows.
2. Clean the input before casting - trim, remove separators with regexp\_replace, or map placeholder values to NULL.
3. Setting spark.sql.ansi.enabled=false brings back NULL-on-error for the whole job, but hides bad data; prefer fixing the cast.

**Docs:** <https://spark.apache.org/docs/latest/sql-ref-ansi-compliance.html>, <https://spark.apache.org/docs/latest/sql-error-conditions.html>

### SPK-SQL-009: Division by zero (ANSI mode)

Matches when: error class `DIVIDE_BY_ZERO`.

A division in the query had a divisor of 0. With ANSI mode on (the default since Spark 4.0, and on many platforms earlier) dividing by zero raises an error instead of returning NULL, so one bad row stops the whole query.

**Likely causes**

- A ratio or average whose denominator can be 0 - counts, totals, durations or quantities that are 0 for some rows or groups.
- A denominator that is 0 because a join or filter left no matching rows for a group.
- Code moved to Spark 4.0, or to a platform with ANSI mode on, that relied on x / 0 returning NULL.

**Fixes**

1. Use try\_divide(a, b), which returns NULL when b is 0, or write the case out - CASE WHEN b = 0 THEN NULL ELSE a / b END.
2. Use NULLIF(b, 0) as the divisor when NULL is the right answer for those rows.
3. Setting spark.sql.ansi.enabled=false brings back NULL for the whole job, but also hides other bad data; prefer fixing the division.

**Docs:** <https://spark.apache.org/docs/latest/sql-ref-ansi-compliance.html>, <https://spark.apache.org/docs/latest/api/sql/index.html#try_divide>

### SPK-SQL-010: Number too large for its type (ANSI overflow)

Matches when: error class `ARITHMETIC_OVERFLOW` or `CAST_OVERFLOW`.

A calculation or cast produced a number too large for its type (a numeric type). With ANSI mode on (the default since Spark 4.0, and on many platforms earlier) an overflow raises an error instead of silently wrapping around to a wrong value.

**Likely causes**

- A sum, product or counter in an INT column that went past 2,147,483,647, or in a BIGINT that went past 9.2 x 10^18.
- Multiplying two large values, such as a price in cents by a quantity, in a type that is too small for the result.
- Casting a BIGINT or a large DECIMAL to INT, or converting epoch milliseconds as if they were seconds.
- Bad input - a sentinel value such as 9999999999 or a corrupt number - flowing into arithmetic.

**Fixes**

1. Cast to a wider type before the arithmetic - BIGINT, or DECIMAL(38, s) for money - so the result fits.
2. Use the try\_ functions (try\_add, try\_multiply, try\_cast) to get NULL for rows that overflow, then decide what to do with them.
3. Look for the rows with extreme values; an overflow is often the first sign of bad input.
4. Setting spark.sql.ansi.enabled=false brings back the old wrap-around behaviour, which gives wrong numbers without an error; prefer a wider type.

**Docs:** <https://spark.apache.org/docs/latest/sql-ref-ansi-compliance.html>, <https://spark.apache.org/docs/latest/sql-ref-datatypes.html>

## Dependency

### SPK-ENV-001: Class not found on the driver or executors

Matches when: exception `java.lang.ClassNotFoundException` or `java.lang.NoClassDefFoundError`.

The JVM could not load the class named in the error. The jar that contains it is not on the classpath of the process that needed it, or it was built for a different Scala or Spark version. "Could not initialize class" is different: the class was found but its static initialiser failed earlier, so look for an ExceptionInInitializerError above.

**Likely causes**

- The library was not passed to the job (--jars, --packages or spark.jars.packages), or only reached the driver.
- The artifact was built for another Scala version (\_2.12 versus \_2.13) or Spark version.
- A dependency marked "provided" in the build that the cluster does not actually provide.
- A data source package that is not installed, such as Delta, Avro or a JDBC driver.

**Fixes**

1. Add the dependency with --packages group:artifact\_&lt;scala version>:&lt;version> (or spark.jars.packages), or ship the jar with --jars so executors get it too.
2. Match the Scala and Spark versions of every library to the cluster (spark-submit --version shows both).
3. Build an assembly (fat) jar that bundles your dependencies, shading the ones that clash with Spark's.
4. For "Could not initialize class", find the first ExceptionInInitializerError in the executor log and fix that error.

**Docs:** <https://spark.apache.org/docs/latest/submitting-applications.html#advanced-dependency-management>, <https://spark.apache.org/docs/latest/configuration.html#runtime-environment>

### SPK-ENV-002: Library version conflict (method or field missing at runtime)

Matches when: exception `java.lang.NoSuchMethodError` or `java.lang.NoSuchFieldError` or `java.lang.AbstractMethodError` or `java.lang.IncompatibleClassChangeError`.

Code was compiled against one version of a library but a different version was loaded at runtime, and the method or field it calls does not exist there. With Spark this is nearly always two versions of the same library on the classpath - yours and the one Spark or the platform ships - or a jar built for another Spark or Scala version.

**Likely causes**

- Your job bundles a different version of a library that Spark also uses (Guava, Jackson, Netty, protobuf, commons-\*), and Spark's copy wins.
- A connector or library built for a different Spark or Scala version.
- Two jars on --jars that contain different versions of the same classes.

**Fixes**

1. Look at the class in the error and find every jar that provides it (mvn dependency:tree, sbt dependencyTree or gradle dependencies).
2. Use the library versions that match the cluster's Spark, or shade (relocate) your copy in the assembly jar.
3. As a last resort, try spark.driver.userClassPathFirst and spark.executor.userClassPathFirst, which prefer your jars but can break other things.

**Docs:** <https://spark.apache.org/docs/latest/submitting-applications.html#bundling-your-applications-dependencies>, <https://spark.apache.org/docs/latest/configuration.html#runtime-environment>

### SPK-PY-002: Python version on the executors differs from the driver

Matches when: exception `PythonException` or `Exception` or `RuntimeError` or `PySparkRuntimeError`, and message matches `Python in worker has different version`.

The executors started Python of one version while the driver runs Python of another. PySpark pickles functions and data between the two, and that only works when both run the same minor version, so every task using Python fails at once.

**Likely causes**

- PYSPARK\_PYTHON is not set, so the executors use whatever python3 is first on the nodes' PATH, while the driver runs in a virtualenv, conda environment or notebook kernel.
- The nodes' image was upgraded, or the job runs on a cluster whose image differs from the one it was written for.
- spark.pyspark.python or spark.pyspark.driver.python points at different interpreters.

**Fixes**

1. Point both sides at the same interpreter - set spark.pyspark.python (and spark.pyspark.driver.python) or PYSPARK\_PYTHON and PYSPARK\_DRIVER\_PYTHON to the same path on every node.
2. Ship the environment with the job - pack a virtualenv or conda environment and pass it with spark.archives (for example pyspark\_venv.tar.gz#environment) and PYSPARK\_PYTHON=./environment/bin/python.
3. On managed platforms, choose a runtime or image whose Python matches the one you develop with.

**Docs:** <https://spark.apache.org/docs/latest/api/python/user_guide/python_packaging.html>, <https://spark.apache.org/docs/latest/configuration.html#runtime-environment>

### SPK-PY-003: Python module not installed where the code runs

Matches when: exception `ModuleNotFoundError` or `ImportError`, and message matches `No module named`.

Python could not import a module. When the traceback comes from a Python worker (inside a PythonException), the package is installed on the driver but not on the executors, which run your functions in their own Python; otherwise it is missing from the driver's environment itself.

**Likely causes**

- The package was installed with pip on the driver or in the notebook only, not on the cluster's nodes.
- Your own modules (a utils.py, a package next to the job) were not shipped with the job.
- The executors use a different Python, or a different environment, from the driver.

**Fixes**

1. Ship your own code with the job - --py-files with a .zip or .whl of your package, or SparkContext.addPyFile().
2. Ship third-party packages as a packed environment with spark.archives (virtualenv, conda-pack or PEX), and point PYSPARK\_PYTHON at its interpreter.
3. On managed platforms, install the library at cluster or job level, not only in the notebook session.
4. Import inside the function that runs on executors only what is available there, and check that the module name matches the package's import name.

**Docs:** <https://spark.apache.org/docs/latest/api/python/user_guide/python_packaging.html>, <https://spark.apache.org/docs/latest/submitting-applications.html#bundling-your-applications-dependencies>

## Storage

### SPK-DLT-001: Path or table is not a Delta table

Matches when: exception `AnalysisException` or `DeltaAnalysisException`, and message matches `is not a Delta table` or `^\[DELTA_MISSING_DELTA_TABLE\]`.

Spark was asked to treat the path or table as a Delta table, but there is no Delta transaction log (\_delta\_log) there. Delta operations - MERGE, UPDATE, DELETE, time travel, DeltaTable.forPath - only work on tables written in Delta format.

**Likely causes**

- The path has a typo, points at a parent or child folder, or uses a different scheme or bucket than where the table lives.
- The data there was written as Parquet (or another format) and never converted to Delta.
- The table has not been created yet in this environment, or its \_delta\_log was deleted.

**Fixes**

1. Check the exact location - list it and look for a \_delta\_log folder, or use DESCRIBE DETAIL on the table.
2. If the data is Parquet and should be Delta, convert it once with CONVERT TO DELTA parquet.`/path/to/table` (or DeltaTable.convertToDelta).
3. Create the table before the job that merges into it, or have the job create it when DeltaTable.isDeltaTable() is false.

**Docs:** <https://docs.delta.io/latest/delta-utility.html#convert-a-parquet-table-to-a-delta-table>, <https://docs.delta.io/latest/delta-update.html>

### SPK-DLT-002: Files the query was reading were changed or removed

Matches when: exception `FileNotFoundException` or `SparkFileNotFoundException` or `DeltaFileNotFoundException` or `SparkException`, and message matches `underlying files have been updated` or `A file referenced in the transaction log cannot be found` or `^\[DELTA_FILE_NOT_FOUND_DETAILED\]`.

A file the query planned to read, one of the table's data files, was no longer there when a task opened it. The table changed underneath the query: another job overwrote or deleted the files, or the query used a cached list of files that was out of date.

**Likely causes**

- Another job overwrote the table or partition while this one was reading it (mode("overwrite") on a plain Parquet table replaces the files).
- The table was cached (CACHE TABLE, df.cache() or the file listing cache) and the files changed afterwards.
- On Delta, VACUUM removed old files that a long-running query or an old snapshot still needed, or files were deleted by hand instead of with DELETE.

**Fixes**

1. Refresh what Spark knows about the table before reading it again - REFRESH TABLE name, spark.catalog.refreshTable(), or recreate the DataFrame.
2. Do not overwrite a table while other jobs read it - write to a new location and swap, or use Delta, whose readers keep a consistent snapshot.
3. On Delta, keep VACUUM's retention (delta.deletedFileRetentionDuration) longer than your longest query, and never delete table files outside Delta; if files were removed, FSCK REPAIR TABLE drops the missing entries.

**Docs:** <https://spark.apache.org/docs/latest/sql-ref-syntax-aux-cache-refresh-table.html>, <https://docs.delta.io/latest/delta-utility.html#remove-files-no-longer-referenced-by-a-delta-table>

### SPK-ENV-005: Delta write conflicted with a concurrent transaction

Matches when: exception `ConcurrentAppendException` or `ConcurrentDeleteReadException` or `ConcurrentDeleteDeleteException` or `ConcurrentTransactionException` or `MetadataChangedException` or `ProtocolChangedException`.

Another job committed to the same Delta table while this write was running, and the two changes touched the same files or the table metadata (a write conflict). Delta uses optimistic concurrency: the losing transaction is rolled back without changing the table, so retrying is safe, but the conflict will repeat if the jobs keep overlapping.

**Likely causes**

- Two jobs (or a streaming query and a batch job) write to, update or merge into the same partitions at the same time.
- A MERGE, UPDATE or DELETE without a partition filter reads the whole table, so any concurrent append conflicts with it.
- A schema change or table property change (metadata) during another write.

**Fixes**

1. Add the partition column to the MERGE, UPDATE or DELETE condition so each job only reads the partitions it changes.
2. Schedule writers to the same table so they do not overlap, or retry the failed write with a backoff.
3. Partition the table (or use clustering) so concurrent jobs write to different files.

**Docs:** <https://docs.delta.io/latest/concurrency-control.html>

### SPK-SQL-007: Input path does not exist

Matches when: exception `AnalysisException`, and message matches `^\[PATH_NOT_FOUND\]` or `^Path does not exist:`.

Spark was asked to read a path, which does not exist. Paths are listed when the read is planned, so the job stopped before reading any data.

**Likely causes**

- The partition or date folder has not been written yet - the upstream job is late, failed, or wrote no output for that day.
- A typo in the path, or the wrong bucket, scheme (s3 vs s3a, dbfs vs abfss) or environment prefix.
- The path was built from a variable (a date, a run id) that had the wrong value or format.
- A glob pattern matched nothing.

**Fixes**

1. List the parent folder to see what is there (hadoop fs -ls, aws s3 ls, dbutils.fs.ls) and compare it with the path in the error.
2. Wait for the upstream output - add a sensor or a check for the \_SUCCESS marker before the job starts.
3. Print or log the path the job builds, and check the variables that go into it.
4. If a missing input is expected, check that the path exists first and skip the read, instead of reading a folder that may not be there.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/sql-data-sources-generic-options.html>

### SPK-SQL-008: Schema cannot be inferred because there is no data to read

Matches when: exception `AnalysisException`, and message matches `^\[UNABLE_TO_INFER_SCHEMA\]` or `^Unable to infer schema for`.

Spark needs to look at the files to work out their schema, but the path it read has no data files in it. This almost always means the folder is empty, holds only marker files such as \_SUCCESS, or is not the folder the data was written to.

**Likely causes**

- The upstream job wrote no rows for this partition, so the folder is empty or has only \_SUCCESS and metadata files.
- The path points at a parent or sibling folder, or at a partition that has not been written yet.
- The files are in a different format from the one being read (CSV or JSON read as Parquet, Delta read as plain Parquet after a VACUUM).
- All files in the folder are hidden (their names start with \_ or .), so Spark skips them.

**Fixes**

1. List the folder and check that it holds data files of the expected format, not just \_SUCCESS.
2. Pass the schema explicitly with .schema(...) so an empty input gives an empty DataFrame instead of an error.
3. Read the folder with the format it was written in, or read the table by name so the catalog supplies the schema.
4. If empty partitions are expected, skip the read when the folder has no data files.

**Docs:** <https://spark.apache.org/docs/latest/sql-error-conditions.html>, <https://spark.apache.org/docs/latest/sql-data-sources-parquet.html>

## Permissions

### SPK-ENV-003: Access denied by S3 (403)

Matches when: exception `AmazonS3Exception` or `S3Exception` or `AccessDeniedException`, and message matches `Status Code: 403` or `\b403 Forbidden\b` or `Access Denied` or `\bAccessDenied\b`.

S3 refused the request with 403 Access Denied when reading or writing an S3 path. The credentials the job used are valid but are not allowed to do this operation on this bucket or prefix, or the object is encrypted with a KMS key they cannot use.

**Likely causes**

- The IAM role or user used by the cluster lacks s3:GetObject, s3:PutObject, s3:ListBucket or s3:DeleteObject for this bucket and prefix.
- The bucket policy, an S3 access point policy or a VPC endpoint policy denies the request.
- The objects are encrypted with SSE-KMS and the role is not allowed to use the key (kms:Decrypt, kms:GenerateDataKey).
- A different credentials provider than expected is picked up (fs.s3a.aws.credentials.provider, environment variables, instance profile).

**Fixes**

1. Check which identity the job uses (the instance profile or the role in fs.s3a.assumed.role.arn) and test the same call with the AWS CLI using that role.
2. Grant the missing S3 actions on both the bucket (for listing) and the object prefix, and kms:Decrypt / kms:GenerateDataKey on the KMS key if the bucket uses SSE-KMS.
3. Look for explicit Deny statements in the bucket policy, access point and VPC endpoint policies.
4. Writing to another account's bucket may need the bucket-owner-full-control ACL or bucket owner enforced settings.

**Docs:** <https://hadoop.apache.org/docs/stable/hadoop-aws/tools/hadoop-aws/troubleshooting_s3a.html>, <https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshoot-403-errors.html>

## Python

### SPK-PY-001: Python worker crashed

Matches when: exception `SparkException` or `PythonException`, and message matches `Python worker exited unexpectedly` or `Python worker (?:crashed|died)`.

The Python process that runs your Python code next to an executor stopped without raising a Python exception - it was killed or it crashed - so Spark lost the connection to it in the middle of a task. The real reason is outside this stack trace: usually the operating system or the cluster manager killed the process for using too much memory.

**Likely causes**

- Too much memory in Python - a pandas UDF or applyInPandas holding a whole large group, a big object built per row, or a library that loads a model per task - so the worker was killed by the kernel, YARN or Kubernetes.
- A native library (numpy, pyarrow, a database driver) crashed with a segmentation fault.
- The code called os.\_exit() or sys.exit(), or a library did.

**Fixes**

1. Look in the executor's stderr and the node or container logs for the kill - "Killed", "OOMKilled", "exit code 137" or "Segmentation fault" next to the failure time.
2. Give Python memory of its own with spark.executor.pyspark.memory, and raise spark.executor.memoryOverhead, which is where Python's memory comes from when that is not set.
3. Process less at once - smaller groups for applyInPandas, a lower spark.sql.execution.arrow.maxRecordsPerBatch, or more partitions - and load large objects once per partition (mapPartitions) instead of once per row.
4. If it is a crash rather than a kill, pin or upgrade the native libraries so the driver and executors use the same, known-good versions.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#application-properties>, <https://spark.apache.org/docs/latest/api/python/development/debugging.html>

### SPK-PY-005: Python lost its connection to the Spark driver JVM

Matches when: exception `Py4JNetworkError` or `Py4JError` or `ConnectionRefusedError`, and message matches `Answer from Java side is empty` or `Error while receiving` or `trying to connect to the Java server` or `Connection refused` or `Error while sending or receiving`.

PySpark's Python process talks to the driver's JVM over a local Py4J connection, and that connection is gone: the driver JVM stopped or crashed. The Python error only says the other side went away - the reason is in the driver's own output earlier in the log.

**Likely causes**

- The driver JVM ran out of memory, often from collect(), toPandas() or a broadcast of large data, or was killed for exceeding its container memory.
- spark.stop() was called, or the SparkSession was stopped by other code, before the failing call.
- The notebook or session was detached or timed out while a long call was running.

**Fixes**

1. Search the driver log above this error for OutOfMemoryError, "Killed", exit code 137 or "SparkContext was shut down" - that is the real failure.
2. Bring less data to the driver - write results out instead of collect() or toPandas(), use limit() or sample() for inspection, and raise spark.driver.memory and spark.driver.maxResultSize only if you must.
3. Make sure nothing stops the session while it is still in use.

**Docs:** <https://spark.apache.org/docs/latest/api/python/development/debugging.html>, <https://spark.apache.org/docs/latest/configuration.html#application-properties>

### SPK-PY-006: Your Python function raised an error on an executor

Matches when: exception `PythonException`.

A Python function you gave Spark - a UDF, a pandas UDF, or a function passed to map, foreach or applyInPandas - raised an exception while an executor ran it on some row or batch. Spark cannot skip the row, so the task failed, and after its retries the job. The traceback from the worker ends in your code at the line that failed.

**Likely causes**

- A value the code did not expect - a null, an empty string, a wrong type, a malformed field - in some rows only, so the job ran fine on test data.
- A bug in the function that only shows on executors, such as depending on a file, variable or environment that exists only on the driver.

**Fixes**

1. Read the last frames of the worker traceback to find the line, then make the function handle the bad input - check for None, catch the exception and return None or a default.
2. Find the rows that fail by running the same logic on a sample with a try/except that records the input, or with df.filter() on the suspect values.
3. Where a built-in function can do the same work (to\_date, regexp\_extract, when/otherwise, try\_cast), use it instead of a UDF - it is faster and handles nulls.

**Docs:** <https://spark.apache.org/docs/latest/api/python/development/debugging.html>, <https://spark.apache.org/docs/latest/api/python/user_guide/udfandudtf.html>

## Streaming

### SPK-STR-001: Kafka data the stream still needed is gone

Matches when: exception `IllegalStateException` or `SparkException` or `StreamingQueryException`, and message matches `Some data may have been lost because they are not available in Kafka any more` or `some data may have been missed` or `failOnDataLoss` or `^\[KAFKA_DATA_LOSS`.

The query's checkpoint says it should read a topic partition from offset it reached last time, but Kafka no longer has that offset. Spark stops rather than silently skip data, because failOnDataLoss is true by default.

**Likely causes**

- The query was stopped, or fell behind, for longer than the topic's retention (retention.ms or retention.bytes), so Kafka deleted the records it had not read yet.
- The topic was deleted and created again, which starts its offsets from zero.
- The checkpoint was copied from another environment or restored from an old backup.

**Fixes**

1. Decide whether the lost records matter. If they can be recovered elsewhere, reload them; if they cannot, restart with the source option failOnDataLoss set to false to skip past them - it only skips what is already gone.
2. To start again from the current data, use a new checkpoint location with startingOffsets (earliest or latest), accepting the gap or the reprocessing.
3. Keep the query caught up - alert on its lag and on long stops, raise retention on the topic, or give the query more resources (maxOffsetsPerTrigger, more partitions).

**Docs:** <https://spark.apache.org/docs/latest/structured-streaming-kafka-integration.html>

### SPK-STR-002: Two streaming queries share one checkpoint

Matches when: exception `IllegalStateException` or `ConcurrentModificationException` or `StreamingQueryException`, and message matches `another query with same id is already active` or `Multiple streaming queries are concurrently using`.

A streaming query's checkpoint location records its id and progress, and only one running query may use it. A second query started on the same checkpoint while the first was still running, so Spark refused to start it (or stopped one of them) to keep the checkpoint from being corrupted.

**Likely causes**

- The job was started again - by a scheduler retry, a redeploy or a second notebook run - while the previous run was still streaming.
- Two different queries were given the same checkpointLocation, often by copying code.
- A query that looked stopped was still running on another cluster or driver.

**Fixes**

1. Stop the running query first (query.stop(), or stop the old job) and wait for it to finish before starting a new one.
2. Give every query its own checkpointLocation, named after the query and its sink.
3. Make the scheduler run the job as a single instance - no overlapping runs, no retry while the previous attempt is alive.

**Docs:** <https://spark.apache.org/docs/latest/structured-streaming-programming-guide.html#recovering-from-failures-with-checkpointing>

### SPK-STR-003: A Delta table read as a stream was updated or deleted from

Matches when: exception `UnsupportedOperationException` or `StreamingQueryException` or `DeltaUnsupportedOperationException`, and message matches `Detected a data update` or `Detected deleted data` or `^\[DELTA_SOURCE_TABLE_IGNORE_CHANGES\]` or `^\[DELTA_SOURCE_IGNORE_DELETE\]`.

A streaming query reads a Delta table as an append-only source, but version a later version of that table rewrote or deleted existing rows - an UPDATE, DELETE, MERGE or OPTIMIZE-style rewrite. A stream cannot tell which rows changed, so it stops rather than pass on duplicates or miss deletions.

**Likely causes**

- A job or a person ran UPDATE, DELETE or MERGE on the source table, for example a GDPR delete or a backfill.
- The source table is overwritten on every run instead of appended to.
- A maintenance job rewrote files in a way that counts as a change.

**Fixes**

1. If the downstream query only needs new rows, set the Delta source option skipChangeCommits to true (ignoreChanges on older Delta versions); rewrites are then skipped entirely.
2. If updates and deletes must reach the target, read the table's change data feed (readChangeFeed) instead, and apply the changes with MERGE in foreachBatch.
3. To start over from the table's current state, restart the query with a new checkpoint location.

**Docs:** <https://docs.delta.io/latest/delta-streaming.html>, <https://docs.delta.io/latest/delta-change-data-feed.html>

## Cluster

### SPK-CLU-001: Job never got any executors

Matches when: message matches `Initial job has not accepted any resources`.

The job has tasks to run, but no executor with enough free cores and memory ever registered with the driver. Spark does not fail the job for this; it keeps waiting and logging this warning until the job is killed or times out.

**Likely causes**

- Each executor asks for more memory or cores than any node can give - spark.executor.memory plus the memory overhead is above the largest container YARN allows (yarn.scheduler.maximum-allocation-mb) or the node size.
- The queue, pool or namespace is full - other applications hold all its resources, or its quota is smaller than one executor.
- On Kubernetes, the executor pods stay Pending (quota, node selectors, taints) or fail to start (image pull errors).
- On a standalone cluster, no workers are registered with the master, or other applications hold all the cores (spark.cores.max).
- Executors start but cannot connect back to the driver - a firewall, or spark.driver.host set to an address they cannot reach.

**Fixes**

1. Look at the application in the resource manager UI, or the Pending executor pods (kubectl describe pod), to see why no executors were started.
2. Ask for executors that fit on one node - lower spark.executor.memory, spark.executor.memoryOverhead or spark.executor.cores.
3. Run in a queue or pool with free capacity, or wait for the other applications to finish.
4. If executors start and then exit, read their logs for connection errors to the driver, and check spark.driver.host, spark.driver.port and the firewall rules.

**Docs:** <https://spark.apache.org/docs/latest/running-on-yarn.html>, <https://spark.apache.org/docs/latest/running-on-kubernetes.html>

### SPK-CLU-002: Executor removed after its heartbeats stopped

Matches when: message matches `[Hh]eartbeat timed out after \d+ ms` or `with no recent heartbeats: \d+ ms exceeds timeout`.

The driver did not hear from an executor for longer than the timeout ms and removed it, together with the tasks and shuffle files on it. The timeout is spark.network.timeout (120000 ms). An executor that is still alive but stuck - usually in garbage collection - stops sending heartbeats just like one that has died.

**Likely causes**

- Long garbage collection pauses on the executor because its heap is nearly full.
- The executor process or its node went away - a spot or preemptible instance was reclaimed, or the node was decommissioned - so the heartbeats stopped.
- Network problems between the executor and the driver.
- The driver itself was too busy (in GC, or handling a very large number of tasks) to process heartbeats in time.

**Fixes**

1. Check the executor's GC time in the Spark UI and its log for OutOfMemoryError or long pauses; give executors more memory, fewer cores each, or the job more partitions.
2. Check the node's events in the cluster manager for spot reclaims, preemption or decommissioning.
3. Check the driver's memory and GC if many executors time out at once.
4. Raising spark.network.timeout (keeping spark.executor.heartbeatInterval well below it) gives stuck executors more time; use it once the cause is known, not instead of fixing it.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#networking>, <https://spark.apache.org/docs/latest/tuning.html#garbage-collection-tuning>

### SPK-CLU-003: Timed out waiting for a result (Futures timed out)

Matches when: message matches `^Futures timed out after \[`.

Spark waited too long for something to finish and gave up. The error itself is generic; the frames under it say what Spark was waiting for, and each wait has its own timeout setting.

**Likely causes**

- ApplicationMaster.runDriver in the frames - in YARN cluster mode the driver did not create its SparkSession within spark.yarn.am.waitTime (100 s by default), because of slow work before the session is built or a session built with a hard-coded master such as local[\*].
- BroadcastExchangeExec in the frames - a broadcast join took longer than spark.sql.broadcastTimeout (older Spark versions report a broadcast timeout this way).
- RpcTimeout, ask or askSync in the frames - the driver or an executor was too busy, often in long garbage collection pauses, to answer in time (spark.rpc.askTimeout, spark.network.timeout).

**Fixes**

1. In YARN cluster mode, create the SparkSession first in the driver program and remove any .master() call from the code; raise spark.yarn.am.waitTime only if the start-up work is really needed.
2. For a broadcast, remove the broadcast hint or lower spark.sql.autoBroadcastJoinThreshold so Spark uses a sort-merge join, or cache the small side first.
3. For RPC timeouts, look for GC pauses or an overloaded driver first; raise spark.network.timeout once the cause is known.

**Docs:** <https://spark.apache.org/docs/latest/running-on-yarn.html#spark-properties>, <https://spark.apache.org/docs/latest/configuration.html#networking>

### SPK-ENV-004: Too many open files

Matches when: message matches `Too many open files`.

A process hit the operating system's limit on open file handles. Spark keeps many files open at once during shuffles (one per map output being read or written, plus spill files) and when reading many small input files, so a low limit (often 1024) is reached quickly on busy executors.

**Likely causes**

- The open files limit (ulimit -n, or the container's nofile limit) is low for the user running Spark.
- A shuffle with very many partitions, or many concurrent tasks per executor, each holding files open.
- Reading thousands of small files, or code in a UDF that opens files or connections without closing them.

**Fixes**

1. Raise the nofile limit for the Spark user (limits.conf, systemd LimitNOFILE, the YARN NodeManager service, or the container runtime) to 65536 or more.
2. Reduce the number of shuffle partitions or concurrent tasks per executor if they are much higher than needed.
3. Compact small input files, and make sure UDFs close the files and connections they open.

**Docs:** <https://spark.apache.org/docs/latest/configuration.html#shuffle-behavior>, <https://spark.apache.org/docs/latest/tuning.html#level-of-parallelism>

## Performance

### SPK-BRD-001: Broadcast join timed out

Matches when: exception `SparkException`, and message matches `Could not execute broadcast in \d+ secs`.

Spark chose a broadcast join and gave up after &lt;seconds> seconds waiting for the table to be built and sent to the executors. The side being broadcast is either bigger than Spark estimated or slow to compute, because it is recomputed from its whole lineage before it can be broadcast.

**Likely causes**

- Table statistics underestimate the size of the broadcast side, so a large table is broadcast.
- The broadcast side is the result of an expensive query that takes longer than spark.sql.broadcastTimeout.
- A broadcast() hint on a table that has grown over time.
- The driver is busy with garbage collection or has too little memory to build the table.

**Fixes**

1. Remove the broadcast hint or lower spark.sql.autoBroadcastJoinThreshold (set -1 to turn automatic broadcast joins off) so Spark uses a sort-merge join.
2. Compute and cache the small side first (df.cache() then an action), so the broadcast itself is quick.
3. Raise spark.sql.broadcastTimeout if the table is genuinely small but slow to produce.
4. Refresh table statistics (ANALYZE TABLE ... COMPUTE STATISTICS) so size estimates are right.

**Docs:** <https://spark.apache.org/docs/latest/sql-performance-tuning.html#join-strategy-hints-for-sql-queries>, <https://spark.apache.org/docs/latest/sql-performance-tuning.html#other-configuration-options>

## Code

### SPK-JVM-001: Stack overflow from a very deep query plan or lineage

Matches when: exception `java.lang.StackOverflowError`.

A thread ran out of stack space because some code recursed deeper than the JVM's thread stack allows. In Spark this is rarely your own recursion: it is usually Spark walking a query plan or an RDD lineage that has grown thousands of levels deep.

**Likely causes**

- A loop that keeps adding to one DataFrame - withColumn in a loop, repeated union or join, or an iterative algorithm - so the plan or lineage grows with every iteration.
- Very large expressions, such as a CASE WHEN or an OR or IN chain with thousands of branches.
- Deeply nested schemas or data.
- A recursive function or UDF of your own without a working base case.

**Fixes**

1. Cut the lineage every few iterations with df.localCheckpoint(), or df.checkpoint() after setting a checkpoint directory.
2. Add many columns in one select([...]) instead of calling withColumn in a loop, and union a list of DataFrames in one step.
3. Replace very large CASE WHEN or IN expressions with a join to a small lookup table.
4. As a stopgap, raise the thread stack size - spark.driver.extraJavaOptions=-Xss16m and spark.executor.extraJavaOptions=-Xss16m.

**Docs:** <https://spark.apache.org/docs/latest/api/python/reference/pyspark.sql/api/pyspark.sql.DataFrame.localCheckpoint.html>, <https://spark.apache.org/docs/latest/api/python/reference/pyspark.sql/api/pyspark.sql.DataFrame.withColumns.html>
