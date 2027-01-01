import json
import sys
import textwrap

import pytest

from spark_explain.excerpt import Excerpt, ExcerptLine
from spark_explain.suggest import ProviderError, Request
from spark_explain.suggest.command import CommandProvider

ANSWER = {
    "summary": "s",
    "cause": "c",
    "fixes": ["f"],
    "confidence": "medium",
    "evidence": ["boom"],
}

REQUEST = Request(
    excerpt=Excerpt([ExcerptLine("driver.log", 7, "java.lang.IllegalStateException: boom")]),
    root_cause={"kind": "exception", "type": "java.lang.IllegalStateException"},
)


def script(tmp_path, body):
    path = tmp_path / "provider.py"
    path.write_text("import json, sys\nrequest = json.load(sys.stdin)\n" + textwrap.dedent(body))
    return [sys.executable, str(path)]


def test_good_answer(tmp_path):
    cmd = script(tmp_path, f"print(json.dumps({ANSWER!r}))")
    assert CommandProvider(cmd).suggest(REQUEST).confidence == "medium"


def test_request_is_sent_on_stdin(tmp_path):
    seen = tmp_path / "seen.json"
    cmd = script(tmp_path, f"open({str(seen)!r}, 'w').write(json.dumps(request))\nprint(json.dumps({ANSWER!r}))")
    CommandProvider(cmd).suggest(REQUEST)
    doc = json.loads(seen.read_text())
    assert doc["excerpt"] == "driver.log:7| java.lang.IllegalStateException: boom"
    assert doc["answer_schema"]["required"]
    assert "previous_answer_error" not in doc


def test_a_rejected_answer_is_retried_with_the_reason(tmp_path):
    cmd = script(
        tmp_path,
        f"""
        if "previous_answer_error" in request:
            assert "missing 'evidence'" in request["previous_answer_error"]
            print("```json\\n" + json.dumps({ANSWER!r}) + "\\n```")
        else:
            print(json.dumps({{k: v for k, v in {ANSWER!r}.items() if k != "evidence"}}))
        """,
    )
    assert CommandProvider(cmd).suggest(REQUEST).summary == "s"


def test_gives_up_after_the_retry(tmp_path):
    cmd = script(tmp_path, "print('no idea')")
    with pytest.raises(ProviderError, match="rejected 2 times: the answer does not contain a JSON object"):
        CommandProvider(cmd).suggest(REQUEST)
    with pytest.raises(ProviderError, match="rejected 1 time: "):
        CommandProvider(cmd, retries=0).suggest(REQUEST)


def test_failing_command_reports_status_and_stderr(tmp_path):
    cmd = script(tmp_path, "sys.stderr.write('model not loaded\\n'); sys.exit(3)")
    with pytest.raises(ProviderError, match="exited with status 3: model not loaded"):
        CommandProvider(cmd).suggest(REQUEST)


def test_timeout(tmp_path):
    cmd = script(tmp_path, "import time; time.sleep(5)")
    with pytest.raises(ProviderError, match="timed out after 0.5 s"):
        CommandProvider(cmd, timeout=0.5).suggest(REQUEST)


def test_missing_command():
    with pytest.raises(ProviderError, match="not found: no-such-suggester"):
        CommandProvider("no-such-suggester --json").suggest(REQUEST)


def test_command_string_is_split_like_a_shell_and_env_is_passed(tmp_path):
    path = tmp_path / "p.py"
    path.write_text(
        "import json, os, sys\njson.load(sys.stdin)\n"
        f"a = dict({ANSWER!r}); a['summary'] = sys.argv[1] + ' ' + os.environ['SX_MODE']\nprint(json.dumps(a))\n"
    )
    provider = CommandProvider(f'"{sys.executable}" "{path}" "two words"', env={"SX_MODE": "test"})
    assert provider.suggest(REQUEST).summary == "two words test"


def test_invalid_settings():
    with pytest.raises(ValueError, match="empty"):
        CommandProvider("")
    with pytest.raises(ValueError, match="positive"):
        CommandProvider("x", timeout=0)
