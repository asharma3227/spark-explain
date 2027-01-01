## spark-explain: Local disk full while spilling or shuffling

**Root cause:** `java.io.IOException: No space left on device`  
at `examples/logs/airflow-disk-full.log:8`  
via `SparkException` → `IOException`

<details><summary>Top frames</summary>

```text
java.base/java.io.FileOutputStream.writeBytes(Native Method)
```

</details>

### SPK-SHF-003: Local disk full while spilling or shuffling

_Category: shuffle_

An executor or the driver ran out of local disk space. Spark writes shuffle files, spills from sorts and aggregations, and cached blocks that do not fit in memory to its local directories (spark.local.dir, or the volumes YARN and Kubernetes give it); one of those filled up.

**Likely causes**

- A large shuffle or spill, often from skewed keys or a cross join, writing more data than the local disks hold.
- Local directories on a small root volume or /tmp instead of the large data disks.
- Disk caching (MEMORY_AND_DISK, DISK_ONLY) of large datasets.
- Leftover files from earlier jobs on long-running nodes.

**What to try**

1. Point spark.local.dir (SPARK_LOCAL_DIRS, or spark.kubernetes.local.dirs / emptyDir volumes on Kubernetes) at large volumes, or use nodes with bigger local disks.
2. Reduce what is shuffled - filter and select columns early, fix skewed keys, avoid accidental cross joins.
3. Spread the work over more executors so each writes less, and unpersist cached data you no longer need.

**Read more:** [spark.apache.org/…/configuration.html#application-properties](https://spark.apache.org/docs/latest/configuration.html#application-properties) · [spark.apache.org/…/running-on-kubernetes.html#local-storage](https://spark.apache.org/docs/latest/running-on-kubernetes.html#local-storage)

### Other findings

| Finding | Where | Known issue |
| --- | --- | --- |
| py4j.protocol.Py4JJavaError: An error occurred while calling o85.parquet. | `examples/logs/airflow-disk-full.log:14` |  |
| airflow.exceptions.AirflowException: Cannot execute: spark-submit --master yarn --conf spark.executor.memory=8g --name arrow-spark /app/jobs/orders.py. Error code is: 1. | `examples/logs/airflow-disk-full.log:21` |  |
| Task 0 in stage 1.0 failed 4 times | `examples/logs/airflow-disk-full.log:5` | SPK-SHF-003: Local disk full while spilling or shuffling |

<sub>spark-explain 0.2.0 · `examples/logs/airflow-disk-full.log` · 22 lines</sub>
