import json

import pytest

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.excerpt import build_excerpt
from spark_explain.ingest import read_inputs
from spark_explain.matcher import explain
from spark_explain.redact import Redactor
from spark_explain.suggest import ANSWER_SCHEMA, AnswerError, build_request, extract_json, parse_answer

GOOD = {
    "summary": "A Python UDF failed on a value it could not convert to int.",
    "cause": "parse_amount calls int() on 'n/a'.",
    "fixes": ["Return None for non-numeric values.", "Filter rows where amount is 'n/a' first."],
    "confidence": "high",
    "evidence": ["ValueError: invalid literal for int() with base 10: 'n/a'"],
}


def test_valid_answer():
    s = parse_answer(GOOD)
    assert s.confidence == "high" and len(s.fixes) == 2
    assert s.to_dict() == GOOD


@pytest.mark.parametrize(
    "change, message",
    [
        ({"summary": ""}, "'summary' must be a non-empty string"),
        ({"fixes": []}, "'fixes' must have 1 to 8 items"),
        ({"fixes": "do this"}, "'fixes' must be a list"),
        ({"fixes": ["x"] * 9}, "'fixes' must have 1 to 8 items, not 9"),
        ({"confidence": "certain"}, "'confidence' must be one of low, medium, high"),
        ({"evidence": [1]}, "'evidence' must be a list of non-empty strings"),
        ({"extra": 1}, "unexpected 'extra'"),
        ({"cause": "x" * 3001}, "longer than 3000"),
    ],
)
def test_invalid_answers(change, message):
    with pytest.raises(AnswerError, match=message):
        parse_answer({**GOOD, **change})


def test_missing_keys_and_wrong_type():
    with pytest.raises(AnswerError, match="missing 'cause', 'evidence'"):
        parse_answer({k: v for k, v in GOOD.items() if k not in ("cause", "evidence")})
    with pytest.raises(AnswerError, match="must be a JSON object"):
        parse_answer([GOOD])


@pytest.mark.parametrize(
    "text",
    [
        json.dumps(GOOD),
        "```json\n" + json.dumps(GOOD, indent=2) + "\n```",
        "Here is my answer:\n" + json.dumps(GOOD) + "\nHope this helps.",
    ],
)
def test_extract_json_tolerates_fences_and_prose(text):
    assert extract_json(text) == GOOD


def test_extract_json_errors():
    with pytest.raises(AnswerError, match="does not contain a JSON object"):
        extract_json("I don't know")
    with pytest.raises(AnswerError, match="not valid JSON"):
        extract_json("{summary: nope}")


def test_schema_lists_every_field():
    assert set(ANSWER_SCHEMA["required"]) == set(ANSWER_SCHEMA["properties"]) == set(GOOD)


def test_request_payload_is_redacted_and_complete(fixture_path):
    analysis = analyze(read_inputs([fixture_path("yarn_memory_kill.log")]))
    explained = explain(analysis, load_catalog())
    redactor = Redactor()
    request = build_request(analysis, explained, build_excerpt(analysis, redactor), redactor)
    doc = request.payload()
    assert set(doc) == {"instructions", "answer_schema", "root_cause", "known_issue", "excerpt"}
    assert doc["root_cause"]["type"] == "container_killed"
    assert doc["known_issue"]["id"] == "SPK-MEM-003"
    assert "ip-10-0-1-5" not in json.dumps(doc)
    retry = request.payload(previous_error="missing 'fixes'")
    assert "missing 'fixes'" in retry["previous_answer_error"]


def test_request_needs_a_failure(fixture_path):
    analysis = analyze(read_inputs([fixture_path("clean_run.log")]))
    with pytest.raises(ValueError):
        build_request(analysis, [], build_excerpt(analysis), Redactor())
