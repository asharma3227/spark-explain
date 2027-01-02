# Changelog

## 1.0.1 - 2027-01-02

- The README installs from GitHub: the package is not on PyPI yet, so
  `pip install spark-explain` did not work.
- The release workflow publishes to PyPI only once the `PYPI_PUBLISH` repository
  variable is `true`, after the trusted-publisher setup in `docs/releasing.md`. Before,
  every tag failed at the upload with `invalid-publisher`; now the release stops after
  the tested build.

## 1.0.0 - 2027-01-02

The catalog grows to 47 entries and gets tools to browse and review it; large logs are
read in bounded memory; releases are published to PyPI. The command line, the JSON
report, the catalog format and the GitHub Action inputs and outputs are now stable and
follow semantic versioning.

- Releases are built, tested as a wheel and published to PyPI from a version tag, with
  trusted publishing (`docs/releasing.md`).
- [docs/catalog.md](docs/catalog.md): every catalog entry, grouped by category, with its
  match rules, explanation, causes, fixes and links. `spark-explain catalog docs`
  generates it, and a test fails when it is out of date.
- Memory stays bounded on very large logs. The first 100,000 lines of each log are all
  kept; after that, routine INFO and DEBUG lines that cannot be evidence are skipped as
  they are read, with two lines of context kept before each line that stays. The report
  says how many lines were skipped (`lines_skipped` in JSON), and `--keep-lines N`
  changes the budget (0 keeps everything). `benchmarks/large_log.py` measures it: on a
  1,000,000-line log peak memory drops from 326 MiB to 32 MiB with the same root cause.
- `catalog check --strict` also checks how each entry is written - no TODO text, every
  extracted value used, two or more fixes, https docs links, and no emails, keys or
  credentials in the example. CI runs it, and it caught an unused value and an overlong
  title in the built-in catalog.
- `spark-explain catalog list` lists the entries, by category or by the words they
  contain, and `catalog show ID` prints one entry - its match rules in words, the values
  it pulls out, its explanation, causes, fixes and example - or its YAML file to copy.
- Catalog entries for tables or views that cannot be found, input paths that do not
  exist, schemas that cannot be inferred because a folder has no data files, division by
  zero and numeric overflow under ANSI mode. Each matches the messages of Spark 3.3 and
  earlier as well as the error classes of later versions.
- Catalog entries for data problems: a Parquet column whose type differs from the schema
  being read, malformed CSV or JSON records in FAILFAST mode, NULLs written to NOT NULL
  columns, duplicate map keys and two columns with the same name.
- A job that waits for executors that never arrive ("Initial job has not accepted any
  resources") is now a finding, though Spark only logs a warning for it.
- Catalog entries for cluster and runtime failures: no executors, heartbeat timeouts,
  `Futures timed out`, `Task not serializable` and stack overflows from very deep plans.
  The broadcast timeout entry now requires its SparkException, so it still wins over the
  generic timeout it wraps.

## 0.3.0 - 2027-01-02

Reads logs from more places, reports in more ways, and knows 32 failures.

- Logs from Airflow task logs (the Airflow prefix is removed and Spark's own levels are
  kept), Databricks and Jupyter notebook tracebacks, and `yarn logs` output, which is
  split by container.
- A repeated error is shown from the copy that was thrown, with its frames, not from the
  driver's quoted copy in the stage-abort message.
- `--format markdown` for pull requests and CI job summaries, and `--format html`: a
  self-contained page for one log, or a dashboard with `--each`. `-o FILE` writes any
  report to a file.
- `--each` analyses every log (and every YARN container) on its own and groups the root
  causes.
- A GitHub Action (`uses: asharma3227/spark-explain@v0.3.0`) that writes the report to
  the job summary, annotates the root cause, sets `status`, `root-cause`, `entry` and
  `report` outputs, and can fail the step with `fail-on`.
- `spark-explain catalog new LOG` drafts a catalog entry for an unknown failure: match
  rules, a guessed category and a redacted example, ready for you to write the
  explanation and fixes.
- 11 new catalog entries: PySpark worker crashes, Python version mismatches, modules
  missing on executors, functions that cannot be pickled, a lost Py4J connection, errors
  raised in UDFs; Kafka data loss, shared checkpoints, updates in Delta streaming
  sources, paths that are not Delta tables and files changed under a query.
- `examples/` has sample logs with their reports and a dashboard, kept current by the
  test suite.

## 0.2.0 - 2027-01-01

Suggestions for failures the catalog does not know yet.

- `--ai` asks a provider you configure for a suggestion when no catalog entry explains
  the root cause; `--ai-always` asks even when one does. The answer is labelled as not
  coming from the catalog and shows its confidence and the log lines it relies on.
- No model or service is built in. The command provider runs any program that reads a
  JSON request on stdin and prints a JSON answer; plugins can add other providers through
  the `spark_explain.providers` entry point group. `examples/providers/prompt_cli.py`
  adapts commands that take a plain-text prompt.
- Only a short excerpt is sent, never the log, and secrets and personal data are
  redacted first; extra patterns can be added in `~/.config/spark-explain/config.yaml`.
- Answers are validated against a schema and retried once with the reason; evidence that
  is not in the log is flagged and lowers the confidence to low.
- `--dry-run` prints exactly what would be sent, and sends nothing.
- See `docs/suggestions.md` and `docs/privacy.md`.

## 0.1.0 - 2027-01-01

First release.

- Reads Spark driver and executor logs from files, folders, gzip archives and standard
  input, removing colour codes and log4j or ISO-8601 prefixes.
- Parses Java exception chains, PySpark tracebacks (joining `Py4JJavaError` to the Java
  error and unwrapping Python worker errors), Spark error classes and SQLSTATE codes, and
  failures without an exception: YARN memory kills, exit codes, lost executors, heartbeat
  timeouts and stage aborts.
- Chooses the root cause: skips generic wrappers, merges repeats and scores what is left.
- A YAML catalog of 21 known failures covering memory, shuffle, joins, schema, data,
  dependencies, permissions and Delta, with a loader that validates every entry.
- Text and JSON reports, with exit status 0 (failure found), 1 (usage or read error) and
  2 (no failure found).
- `spark-explain catalog check` and `--catalog DIR` for team catalogs.
