## spark-explain: 7 of 7 logs failed

7 explained by the catalog.

| Log | Root cause | Known issue |
| --- | --- | --- |
| `examples/logs/airflow-disk-full.log` | `java.io.IOException: No space left on device` | SPK-SHF-003: Local disk full while spilling or shuffling |
| `examples/logs/databricks-missing-column.txt` | `` AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `amount` cannot be resolved. Did you mean one of the following? [`amt`, `region`, `order_id`, `day`]. SQLSTATE: 42703; `` | SPK-SQL-001: Column cannot be resolved |
| `examples/logs/databricks-notebook-oom.txt` | `java.lang.OutOfMemoryError: Java heap space` | SPK-MEM-001: Out of Java heap memory |
| `examples/logs/emr-s3-access-denied.log` | `com.amazonaws.services.s3.model.AmazonS3Exception: Forbidden (Service: Amazon S3; Status Code: 403; Error Code: 403 Forbidden; Request ID: 7QX9D1Z3M5K8P2R4; Proxy: null)` | SPK-ENV-003: Access denied by S3 (403) |
| `examples/logs/pyspark-udf-bad-value.log` | `ValueError: invalid literal for int() with base 10: 'n/a'` | SPK-PY-006: Your Python function raised an error on an executor |
| `examples/logs/skewed-join-oom.log` | `java.lang.OutOfMemoryError: Java heap space` | SPK-MEM-001: Out of Java heap memory |
| `examples/logs/yarn-memory-overhead.log` | `Container killed for exceeding its physical memory limit: 12.1 GB of 12 GB used` | SPK-MEM-003: Container killed by YARN for exceeding its memory limit |

### Causes

- **SPK-MEM-001** Out of Java heap memory: 2 logs
- **SPK-SHF-003** Local disk full while spilling or shuffling: 1 log
- **SPK-SQL-001** Column cannot be resolved: 1 log
- **SPK-ENV-003** Access denied by S3 (403): 1 log
- **SPK-PY-006** Your Python function raised an error on an executor: 1 log
- **SPK-MEM-003** Container killed by YARN for exceeding its memory limit: 1 log

<sub>spark-explain 0.3.0</sub>
