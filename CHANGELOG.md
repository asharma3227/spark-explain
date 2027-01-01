# Changelog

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
