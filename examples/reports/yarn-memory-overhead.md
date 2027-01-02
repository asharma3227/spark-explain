## spark-explain: Container killed by YARN for exceeding its memory limit

**Root cause:** `Container killed for exceeding its physical memory limit: 12.1 GB of 12 GB used`  
at `examples/logs/yarn-memory-overhead.log:2`, seen 4 times

### SPK-MEM-003: Container killed by YARN for exceeding its memory limit

_Category: memory_

YARN stopped an executor because the whole container used 12.1 GB of its 12 GB physical memory limit. The container limit is the executor heap plus the memory overhead; memory outside the heap (Python workers, Arrow and netty buffers, off-heap memory, thread stacks) counts against the overhead, so this usually means the overhead is too small, not the heap.

**Likely causes**

- PySpark, pandas UDFs or Arrow use memory outside the JVM heap, all charged to spark.executor.memoryOverhead.
- The default overhead (10% of executor memory, at least 384 MB) is too small for the job.
- Large shuffles or many concurrent tasks use a lot of netty and direct buffer memory.
- For virtual memory, the NodeManager's vmem check is too strict for the JVM's address space reservations.

**What to try**

1. Raise spark.executor.memoryOverhead (for example to 2g or 20-30% of spark.executor.memory), or spark.executor.memoryOverheadFactor on Spark 3.3 and later.
2. For PySpark jobs, set spark.executor.pyspark.memory to cap Python worker memory, and keep pandas UDF batches small (spark.sql.execution.arrow.maxRecordsPerBatch).
3. Lower spark.executor.cores so fewer tasks run in one container at the same time.
4. If the limit is virtual memory, ask the cluster admins to raise yarn.nodemanager.vmem-pmem-ratio or disable yarn.nodemanager.vmem-check-enabled.

**Read more:** [spark.apache.org/…/configuration.html#application-properties](https://spark.apache.org/docs/latest/configuration.html#application-properties) · [spark.apache.org/…/running-on-yarn.html](https://spark.apache.org/docs/latest/running-on-yarn.html)

### Other findings

| Finding | Where | Known issue |
| --- | --- | --- |
| Exit code 137: the container was killed with SIGKILL, usually by the OOM killer or the resource manager | `examples/logs/yarn-memory-overhead.log:2` | SPK-MEM-003: Container killed by YARN for exceeding its memory limit |
| Executor 7 lost: Container killed by YARN for exceeding physical memory limits. 12.1 GB of 12 GB physical memory used. Consider boosting spark.executor.memoryOverhead. | `examples/logs/yarn-memory-overhead.log:3`, seen 3 times | SPK-MEM-003: Container killed by YARN for exceeding its memory limit |
| org.apache.spark.SparkException: Job aborted due to stage failure: Task 17 in stage 5.0 failed 4 times, most recent failure: Lost task 17.3 in stage 5.0 (TID 530) (ip-10-0-1-9.ec2.internal executor 11): ExecutorLostFailure (executor 11 e... | `examples/logs/yarn-memory-overhead.log:6` | SPK-MEM-003: Container killed by YARN for exceeding its memory limit |
| Exit code 15 | `examples/logs/yarn-memory-overhead.log:11` |  |
| Task 17 in stage 5.0 failed 4 times | `examples/logs/yarn-memory-overhead.log:6` | SPK-MEM-003: Container killed by YARN for exceeding its memory limit |

<sub>spark-explain 1.0.0 · `examples/logs/yarn-memory-overhead.log` · 11 lines</sub>
