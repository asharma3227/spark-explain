"""The answer a suggestion provider must return, and its validation.

Providers are free-form programs, so their output is checked strictly:
anything that is not a JSON object with exactly the expected types is
rejected with a message that can be sent back to the provider for a retry.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

CONFIDENCE = ("low", "medium", "high")
MAX_FIXES = 8
MAX_EVIDENCE = 10

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["summary", "cause", "fixes", "confidence", "evidence"],
    "properties": {
        "summary": {"type": "string", "description": "One sentence: what failed and why."},
        "cause": {"type": "string", "description": "The likely root cause, explained for a data engineer."},
        "fixes": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": MAX_FIXES,
            "description": "Concrete things to try, most likely first, with exact configuration names.",
        },
        "confidence": {"type": "string", "enum": list(CONFIDENCE)},
        "evidence": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": MAX_EVIDENCE,
            "description": "Lines copied exactly from the excerpt that support the cause.",
        },
    },
    "additionalProperties": False,
}


class AnswerError(ValueError):
    """The provider's answer is not usable; the message says why."""


@dataclass(frozen=True)
class Suggestion:
    summary: str
    cause: str
    fixes: tuple[str, ...]
    confidence: str
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "cause": self.cause,
            "fixes": list(self.fixes),
            "confidence": self.confidence,
            "evidence": list(self.evidence),
        }


def _text(data: dict[str, Any], key: str, limit: int) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AnswerError(f"'{key}' must be a non-empty string")
    value = value.strip()
    if len(value) > limit:
        raise AnswerError(f"'{key}' is longer than {limit} characters")
    return value


def _list(data: dict[str, Any], key: str, *, minimum: int, maximum: int) -> tuple[str, ...]:
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise AnswerError(f"'{key}' must be a list of non-empty strings")
    if not minimum <= len(value) <= maximum:
        raise AnswerError(f"'{key}' must have {minimum} to {maximum} items, not {len(value)}")
    return tuple(v.strip() for v in value)


def parse_answer(data: Any) -> Suggestion:
    """Validate a decoded answer against :data:`ANSWER_SCHEMA`."""
    if not isinstance(data, dict):
        raise AnswerError("the answer must be a JSON object")
    missing = [k for k in ANSWER_SCHEMA["required"] if k not in data]
    if missing:
        raise AnswerError("missing " + ", ".join(f"'{k}'" for k in missing))
    extra = sorted(set(data) - set(ANSWER_SCHEMA["properties"]))
    if extra:
        raise AnswerError("unexpected " + ", ".join(f"'{k}'" for k in extra))
    confidence = data["confidence"]
    if confidence not in CONFIDENCE:
        raise AnswerError(f"'confidence' must be one of {', '.join(CONFIDENCE)}")
    return Suggestion(
        summary=_text(data, "summary", 400),
        cause=_text(data, "cause", 3000),
        fixes=_list(data, "fixes", minimum=1, maximum=MAX_FIXES),
        confidence=confidence,
        evidence=_list(data, "evidence", minimum=0, maximum=MAX_EVIDENCE),
    )


def extract_json(text: str) -> Any:
    """Decode the JSON object in a provider's output.

    Accepts plain JSON, JSON in a fenced code block, or JSON surrounded by a
    line of prose, because command-line tools often add those.
    """
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AnswerError(f"the answer is not valid JSON: {exc.msg} at character {exc.pos}") from None
    raise AnswerError("the answer does not contain a JSON object")
