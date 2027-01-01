# Changelog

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
