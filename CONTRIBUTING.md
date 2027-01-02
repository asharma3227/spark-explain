# Contributing

The most useful contribution is a catalog entry for a failure you have debugged. If you
have spent an afternoon on a Spark error, an entry means the next person gets the answer
in a second.

## Adding a catalog entry

The quickest start is a draft made from the log itself:

```bash
spark-explain catalog new driver.log --id SPK-SHF-004 -o src/spark_explain/catalog/entries/
```

It fills in the match rules, a guessed category and a redacted example, and leaves the
title, explanation, causes and fixes as TODO. Check everything it wrote - the rules are a
starting point, and redaction only catches the usual suspects - then work through the
steps below.

Before writing one, search for an entry that already covers the failure -
`spark-explain catalog list <words>` - and read a close one with `catalog show ID` to see
how its rules and text are put together.

1. Pick an id: `SPK-<AREA>-<NNN>`, using an existing area (`MEM`, `SHF`, `BRD`, `SER`,
   `SQL`, `DAT`, `CLU`, `ENV`, `PY`, `STR`, `DLT`, `JVM`) or a new short one, and the next
   free number. Name the file after the id:
   `src/spark_explain/catalog/entries/SPK-SHF-004.yaml`.
2. Write the match rules as tightly as you can:
   - `error_class` when Spark gives one (it matches the class and its sub-classes);
   - `exception` for the Java or Python exception type (full or short name);
   - `message` regexes for the wording, searched in the exception message;
   - `text` only for evidence that is elsewhere in the log.
   Keys are combined with AND, items in a list with OR. `error_class`, `exception` and
   `message` must all hold for the same exception in the chain.
3. Explain it for someone who has not seen it before: what happened, in one paragraph;
   the usual causes; fixes in the order you would try them, with the exact configuration
   names. Use `extract` patterns with named groups to put values from the log into the
   text (`{limit}`, or `{limit|fallback text}` when a log might not contain it).
4. Link the documentation that backs the fixes (Spark, Delta, Hadoop or cloud docs).
5. Add an `example`: a short excerpt of a real log showing the failure, with hostnames,
   paths, account ids and anything private replaced.
6. Run the checks:

   ```bash
   spark-explain catalog check --strict
   spark-explain catalog docs -o docs/catalog.md
   python -m pytest
   ```

   `catalog check` fails if your example is not explained by your entry, or if it is
   explained by another entry first - in that case one of the two match rules is too
   loose. `--strict` (what CI runs) also fails on TODO text left from a draft, an
   extracted value the text never uses, fewer than two fixes, missing or non-https docs
   links, and an example that still contains an email address, key or credential. The
   tests fail if `docs/catalog.md` was not regenerated after a change to an entry.

Keep one failure per entry. If two different problems share an exception type (for
example two causes of `FileNotFoundException`), give each its own entry with a `message`
rule that tells them apart.

## Working on the code

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
python -m pytest
```

- Parsing lives in `ingest.py` (reading and cleaning lines), `javatrace.py`, `pytrace.py`,
  `errorclass.py` and `signals.py`; `analysis.py` ranks findings and picks the root cause;
  `matcher.py` applies the catalog; `report.py` renders it.
- Add a test with a realistic log excerpt for any parsing change. Fixtures are in
  `tests/fixtures/`.
- Keep the JSON report backwards compatible: add fields, do not rename or remove them.
