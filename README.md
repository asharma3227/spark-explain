# spark-explain

Explain why a Spark or PySpark job failed.

A failed Spark job leaves thousands of log lines behind: retried tasks, the same stack
trace four times, a `Py4JJavaError` wrapping a `SparkException` wrapping the real error,
and shutdown noise after it. `spark-explain` reads the log, finds the root cause, and
explains it with a catalog of known failures written in plain YAML that anyone can add to.

```text
$ spark-explain yarn_memory_kill.log
spark-explain 1.0.1: yarn_memory_kill.log, 11 lines

ROOT CAUSE
  Container killed for exceeding its physical memory limit: 12.1 GB of 12 GB used
  at yarn_memory_kill.log:2, seen 4 times

KNOWN ISSUE  SPK-MEM-003  Container killed by YARN for exceeding its memory limit  [memory]
  YARN stopped an executor because the whole container used 12.1 GB of its 12 GB
  physical memory limit. The container limit is the executor heap plus the memory
  overhead; memory outside the heap (Python workers, Arrow and netty buffers, off-heap
  memory, thread stacks) counts against the overhead, so this usually means the overhead
  is too small, not the heap.

  Likely causes
    - PySpark, pandas UDFs or Arrow use memory outside the JVM heap, all charged to
      spark.executor.memoryOverhead.
    ...

  What to try
    1. Raise spark.executor.memoryOverhead (for example to 2g or 20-30% of
       spark.executor.memory), or spark.executor.memoryOverheadFactor on Spark 3.3 and
       later.
    ...
```

## Install

```bash
pip install git+https://github.com/asharma3227/spark-explain@v1.0.1
```

The package is not on PyPI yet; releases are built and tested for it, and
[docs/releasing.md](docs/releasing.md) has the one-time setup that switches publishing on.

Python 3.10 or later. The only dependency is PyYAML.

## Use

```bash
spark-explain driver.log                  # one log
spark-explain driver.log executor-*.log   # several logs of one job, analysed together
spark-explain logs/                       # a folder, read recursively (.gz files too)
yarn logs -applicationId app_123 | spark-explain   # standard input
spark-explain --format json driver.log    # machine-readable report
```

| Option | What it does |
| --- | --- |
| `-f, --format text\|json\|markdown\|html` | Report format. JSON has a stable shape with a `status` of `explained`, `unexplained` or `no_failure`; Markdown suits pull requests; HTML is a self-contained page, and a dashboard with `--each`. |
| `-o, --output FILE` | Write the report to a file instead of standard output. |
| `--catalog DIR` | Add a folder of your own catalog entries (repeatable, or set `SPARK_EXPLAIN_CATALOG`). |
| `--each` | Analyse every log on its own (each file, each YARN container) and print a table of root causes, grouped. |
| `--top N` | How many other findings to list after the root cause (default 5). |
| `--keep-lines N` | Keep every line of the first N lines of each log (default 100,000); after that, skip routine INFO and DEBUG lines that cannot be evidence. `0` keeps everything. |
| `--ai`, `--ai-always` | Ask the configured provider for a suggestion when the catalog has no answer (or always). |
| `--dry-run` | Print the exact request a provider would receive; send nothing. |

Exit status: `0` a failure was found (with or without a known explanation), `1` a usage
or read error, `2` the logs show no failure.

[examples/](examples/) has sample logs - a skewed join, an S3 403 on EMR, a YARN memory
kill, Airflow and Databricks output, a failing UDF - with the report for each and a
dashboard of all of them.

## What it understands

- Spark's log4j layout and ISO-timestamp layouts (EMR, Kubernetes, log4j2), with colour
  codes removed; driver logs, executor `stderr`, `yarn logs` output and notebook copies.
- Java stack traces with `Caused by`, `... N more` and `Suppressed`, including the task
  failure quoted inside a `Job aborted due to stage failure` message.
- PySpark tracebacks: a `Py4JJavaError` is joined to the Java error it wraps, and the
  worker traceback inside a `PythonException` becomes its cause, so the root cause is the
  line in your UDF. Notebook tracebacks (Databricks, Jupyter) are read too.
- Airflow task logs: the Airflow prefix is removed and Spark's own log levels are kept.
- `yarn logs` output is split by container, so `--each` reports every container.
- Spark error classes (`[UNRESOLVED_COLUMN.WITH_SUGGESTION]`) and SQLSTATE codes.
- Failures without an exception: YARN memory kills, exit codes such as 137 and 143, lost
  executors, heartbeat timeouts, stage aborts, and jobs left waiting for executors that
  never come.

### How the root cause is chosen

Each exception chain is reduced to its deepest cause that is not a generic wrapper
(`Job aborted`, `Py4JJavaError`, `ExecutionException`). Repeats of the same error are
merged, ignoring task ids, hosts and numbers, and counted. Findings are then scored:
specific errors beat wrappers, error classes beat plain messages, `ERROR` beats `WARN`,
shutdown noise after the failure counts for little, and a container kill beats the job
abort it caused.

### Large logs

Logs are read line by line, gzip included, and memory stays bounded: after the first
100,000 lines of each log, routine INFO and DEBUG lines are skipped as they are read
unless they can be evidence (an exception, an exit code, a kill, a lost executor). Warnings,
errors, their stack frames and two lines of context before each are always kept, and
line numbers still point at the original file. From `benchmarks/large_log.py`, a
1,000,000-line (127 MiB) driver log with an executor OOM near the end:

| Lines kept | Time | Peak memory | Root cause |
| --- | ---: | ---: | --- |
| first 100,000, then evidence (default) | 10.8 s | 32 MiB | SPK-MEM-001 |
| all (`--keep-lines 0`) | 13.9 s | 326 MiB | SPK-MEM-001 |

Times are with memory tracing on, which slows Python down; without it both are faster.

## In GitHub Actions

Add a step after the job that produced the logs. The report goes to the job summary, the
root cause becomes an error annotation, and the step's outputs say what was found:

```yaml
- name: Explain the Spark failure
  if: failure()
  id: explain
  uses: asharma3227/spark-explain@v1.0.1
  with:
    logs: logs/**/*.log          # files, folders or globs
    catalog: ops/spark-catalog   # optional: your own entries
    fail-on: never               # or: failure, unexplained
- run: echo "${{ steps.explain.outputs.status }} ${{ steps.explain.outputs.entry }}"
```

Outputs: `status` (`explained`, `unexplained` or `no_failure`), `root-cause`, `entry`
(the catalog entry id; ids separated by commas with `each: true`) and `report` (the path of
the JSON report).

## Suggestions for unknown failures

When no catalog entry matches, `spark-explain --ai driver.log` can ask a provider you
configure - a local model, an internal service, any command that speaks JSON - for a
suggestion. Only a short, redacted excerpt is sent, the answer is clearly labelled, and
its evidence is checked against the log. `--dry-run` shows exactly what would be sent.
See [docs/suggestions.md](docs/suggestions.md) and [docs/privacy.md](docs/privacy.md).

## The catalog

Known failures live in [`src/spark_explain/catalog/entries`](src/spark_explain/catalog/entries),
one YAML file each:

```yaml
id: SPK-SHF-003
title: Local disk full while spilling or shuffling
category: shuffle
match:
  message: 'No space left on device'
explanation: >
  An executor or the driver ran out of local disk space. ...
causes:
  - A large shuffle or spill, often from skewed keys or a cross join, ...
fixes:
  - Point spark.local.dir (SPARK_LOCAL_DIRS, or spark.kubernetes.local.dirs ...) at large volumes ...
docs:
  - https://spark.apache.org/docs/latest/configuration.html#application-properties
example: |
  java.io.IOException: No space left on device
  	at java.base/java.io.FileOutputStream.writeBytes(Native Method)
```

Match rules can use an error class, an exception type, a message regex and a regex over
the whole log; named groups in `extract` patterns fill `{placeholders}` in the text. Every
entry carries an example log, and `spark-explain catalog check` verifies that each entry
explains its own example ahead of every other entry.

To browse the catalog without opening the files:

```bash
spark-explain catalog list                       # every entry
spark-explain catalog list --category memory     # one category
spark-explain catalog list delta checkpoint      # entries that mention every word
spark-explain catalog show SPK-MEM-003           # rules, explanation, causes, fixes, example
spark-explain catalog show SPK-MEM-003 -f yaml   # the file itself, to copy for a new entry
```

Both take `--catalog DIR` to include your own entries, and `-f json` for scripts. The
whole catalog is also in [docs/catalog.md](docs/catalog.md), generated from the entries
by `spark-explain catalog docs`.

The catalog covers:

| Area | Entries |
| --- | --- |
| Memory | Java heap space, GC overhead limit, YARN container memory kills, exit code 137, `spark.driver.maxResultSize`, the 2 GB row/block limit |
| Shuffle and joins | fetch failures, lost shuffle output, local disk full, broadcast timeouts, Kryo buffer overflow |
| SQL, schema and data | unresolved columns, missing tables and views, missing input paths, schemas that cannot be inferred from an empty folder, ambiguous references, Delta schema mismatch, Spark 3 datetime parsing, ANSI cast errors, division by zero, numeric overflow |
| Data quality | Parquet files whose column type differs from the table, malformed CSV or JSON records, NULLs in NOT NULL columns, duplicate map keys, duplicate column names |
| Cluster and runtime | jobs that never get executors, executors removed after heartbeat timeouts, `Futures timed out`, `Task not serializable`, stack overflows from very deep plans |
| Environment | missing classes, library version conflicts, S3 403, too many open files, Delta concurrent writes |
| Streaming and Delta | Kafka data lost before it was read, two queries on one checkpoint, updates in a Delta streaming source, paths that are not Delta tables, files changed under a running query |
| PySpark | crashed Python workers, driver/executor Python version mismatch, modules missing on executors, functions that capture what cannot be pickled, a lost Py4J connection to the driver, errors raised inside UDFs |

### Your own entries

Put entries for your platform in a folder and pass it with `--catalog` (or
`SPARK_EXPLAIN_CATALOG`). An entry with the same id as a built-in one replaces it, so you
can point fixes at your own runbooks. Check them with:

```bash
spark-explain catalog check --catalog ./our-catalog --extra-only
```

To start an entry for a failure the catalog does not know yet, draft one from its log.
The match rules and a redacted example are filled in; you write the explanation and
fixes:

```bash
spark-explain catalog new driver.log -o ./our-catalog/ --catalog ./our-catalog
```

Entries that would help everyone are very welcome upstream; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT
