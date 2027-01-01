from spark_explain.analysis import analyze
from spark_explain.catalog import Catalog, parse_entry
from spark_explain.ingest import parse_lines, read_inputs
from spark_explain.matcher import explain


def catalog(*entries):
    base = {"title": "t", "category": "memory", "explanation": "e", "fixes": ["f"]}
    return Catalog([parse_entry({**base, **e}, e["id"]) for e in entries])


def analysis_of(text):
    return analyze([parse_lines("t.log", text.splitlines())])


CHAIN = """\
24/01/15 10:00:00 ERROR Executor: Exception in task 1.0 in stage 3.0 (TID 9)
org.apache.spark.shuffle.FetchFailedException: Failed to connect to ip-10-0-1-7/10.0.1.7:7337
\tat org.apache.spark.storage.ShuffleBlockFetcherIterator.throwFetchFailedException(ShuffleBlockFetcherIterator.scala:1166)
Caused by: java.io.IOException: Failed to connect to ip-10-0-1-7/10.0.1.7:7337
\tat org.apache.spark.network.client.TransportClientFactory.createClient(TransportClientFactory.java:285)
"""


def test_exception_rule_matches_any_member_of_the_chain():
    result = analysis_of(CHAIN)
    assert result.root_cause.record.short_type == "IOException"
    (ex,) = explain(result, catalog({"id": "SPK-SHF-001", "match": {"exception": "FetchFailedException"}}))
    assert ex.best.entry.id == "SPK-SHF-001"
    assert ex.best.record.short_type == "FetchFailedException"
    assert ex.best.depth == 0


def test_rules_for_one_exception_must_hold_for_the_same_member():
    cat = catalog({
        "id": "SPK-TST-001",
        "match": {"exception": "FetchFailedException", "message": "Connection reset"},
    })
    (ex,) = explain(analysis_of(CHAIN), cat)
    assert ex.best is None


def test_short_and_full_exception_names():
    cat = catalog(
        {"id": "SPK-TST-001", "match": {"exception": "java.io.IOException"}},
        {"id": "SPK-TST-002", "match": {"exception": "io.IOException"}},
        {"id": "SPK-TST-003", "match": {"exception": "OException"}},  # not a name boundary
    )
    (ex,) = explain(analysis_of(CHAIN), cat)
    assert [m.entry.id for m in ex.matches] == ["SPK-TST-001", "SPK-TST-002"]


def test_most_specific_entry_wins_then_the_deeper_match():
    cat = catalog(
        {"id": "SPK-TST-001", "match": {"message": "Failed to connect"}},
        {"id": "SPK-TST-002", "match": {"exception": "FetchFailedException"}},
        {"id": "SPK-TST-003", "match": {"exception": "java.io.IOException", "message": "Failed to connect"}},
        {"id": "SPK-TST-004", "match": {"exception": ["FetchFailedException", "IOException"]}},
    )
    (ex,) = explain(analysis_of(CHAIN), cat)
    assert [m.entry.id for m in ex.matches] == ["SPK-TST-003", "SPK-TST-004", "SPK-TST-002", "SPK-TST-001"]
    assert ex.matches[1].depth == 1  # SPK-TST-004 matched the IOException, deeper than 002's match


def test_error_class_matches_itself_and_its_sub_classes():
    text = (
        "org.apache.spark.sql.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or "
        "function parameter with name `amount` cannot be resolved. SQLSTATE: 42703\n\tat a.B.c(B.scala:1)\n"
    )
    cat = catalog(
        {"id": "SPK-TST-001", "match": {"error_class": "UNRESOLVED_COLUMN"}},
        {"id": "SPK-TST-002", "match": {"error_class": "UNRESOLVED_COLUMN.WITH_SUGGESTION"}},
        {"id": "SPK-TST-003", "match": {"error_class": "UNRESOLVED"}},
    )
    (ex,) = explain(analysis_of(text), cat)
    assert sorted(m.entry.id for m in ex.matches) == ["SPK-TST-001", "SPK-TST-002"]


def test_signals_match_on_their_line_and_values_are_extracted(fixture_path):
    cat = catalog({
        "id": "SPK-TST-001",
        "match": {"message": "Container killed by YARN for exceeding"},
        "extract": ["(?P<used>[\\d.]+ GB) of (?P<limit>[\\d.]+ GB) physical", "overheadMb=(?P<overhead>\\d+)"],
        "explanation": "Used {used} of {limit}; overhead is {overhead}.",
        "fixes": ["Raise memory above {limit}."],
    })
    result = analyze(read_inputs([fixture_path("yarn_memory_kill.log")]))
    ex = explain(result, cat)[0]
    assert ex.best.values == {"used": "12.1 GB", "limit": "12 GB"}
    assert ex.best.explanation == "Used 12.1 GB of 12 GB; overhead is <overhead>."
    assert ex.best.fixes == ["Raise memory above 12 GB."]


def test_exception_rules_never_match_a_signal(fixture_path):
    cat = catalog({"id": "SPK-TST-001", "match": {"exception": "SparkException", "message": "Container killed"}})
    result = analyze(read_inputs([fixture_path("yarn_memory_kill.log")]))
    root, *_ = explain(result, cat)
    assert root.finding.kind == "signal" and root.best is None


def test_text_rules_search_the_whole_log():
    text = CHAIN + "24/01/15 10:00:09 WARN DiskBlockManager: disk /mnt/tmp is 99% full\n"
    cat = catalog(
        {"id": "SPK-TST-001", "match": {"text": "is 9\\d% full"}},
        {"id": "SPK-TST-002", "match": {"text": "is 9\\d% full", "exception": "NoSuchThing"}},
    )
    (ex,) = explain(analysis_of(text), cat)
    assert [m.entry.id for m in ex.matches] == ["SPK-TST-001"]


def test_builtin_catalog_explains_the_heap_fixture(fixture_path):
    from spark_explain.catalog import load_catalog

    result = analyze(read_inputs([fixture_path("executor_oom.log")]))
    assert explain(result, load_catalog())[0].best.entry.id == "SPK-MEM-001"


def test_placeholder_fallback_text_is_used_when_the_log_lacks_the_value(fixture_path):
    cat = catalog({
        "id": "SPK-TST-001",
        "match": {"message": "Container killed by YARN"},
        "extract": ["(?P<limit>[\\d.]+ GB) physical", "overheadMb=(?P<overhead>\\d+)"],
        "explanation": "Limit {limit|unknown}; overhead {overhead|the default overhead}.",
    })
    best = explain(analyze(read_inputs([fixture_path("yarn_memory_kill.log")])), cat)[0].best
    assert best.explanation == "Limit 12 GB; overhead the default overhead."


def test_values_come_from_the_chain_before_the_rest_of_the_log():
    text = (
        "24/01/15 10:00:00 INFO FileSourceStrategy: Pushed Filters for s3a://other-bucket/logs\n"
        "java.nio.file.AccessDeniedException: s3a://acme-raw/orders: getFileStatus on s3a://acme-raw/orders\n"
        "\tat org.apache.hadoop.fs.s3a.S3AUtils.translateException(S3AUtils.java:255)\n"
        "Caused by: com.amazonaws.services.s3.model.AmazonS3Exception: Forbidden (Service: Amazon S3; Status Code: 403)\n"
        "\tat com.amazonaws.http.AmazonHttpClient.handleErrorResponse(AmazonHttpClient.java:1879)\n"
    )
    cat = catalog({
        "id": "SPK-TST-001",
        "match": {"exception": "AmazonS3Exception", "message": "Status Code: 403"},
        "extract": ["(?P<path>s3a?://[^\\s:]+)"],
        "explanation": "Denied on {path}.",
    })
    (ex,) = explain(analysis_of(text), cat)
    assert ex.best.explanation == "Denied on s3a://acme-raw/orders."
