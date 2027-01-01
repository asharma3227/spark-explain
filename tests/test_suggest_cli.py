import json
import sys
import textwrap

import pytest

from spark_explain import cli
from spark_explain.catalog import Catalog
from spark_explain.cli import main
from spark_explain.config import ConfigError, load_config
from spark_explain.suggest import ProviderError
from spark_explain.suggest import plugins

ANSWER = {
    "summary": "parse_amount fails on the placeholder value 'n/a'.",
    "cause": "The UDF calls int() on every amount, and some rows contain 'n/a'.",
    "fixes": ["Return None when the value is not numeric.", "Clean the column before the UDF."],
    "confidence": "high",
    "evidence": ["ValueError: invalid literal for int() with base 10: 'n/a'", "not in the log at all"],
}


@pytest.fixture(autouse=True)
def udf_failure_unexplained(monkeypatch):
    """These tests ask about the UDF log as an unexplained failure, so hide the catch-all UDF entry."""
    real = cli.load_catalog

    def load(extra=()):
        return Catalog([e for e in real(extra) if e.id != "SPK-PY-006"])

    monkeypatch.setattr(cli, "load_catalog", load)


@pytest.fixture
def provider(tmp_path, monkeypatch):
    """Configure a provider script that records its request and prints ANSWER (or what the test sets)."""

    def make(answer=ANSWER, extra_config=""):
        seen = tmp_path / "request.json"
        script = tmp_path / "suggester.py"
        script.write_text(
            "import json, sys\n"
            f"open({str(seen)!r}, 'w').write(sys.stdin.read())\n"
            f"print(json.dumps({answer!r}))\n"
        )
        cfg = tmp_path / "config.yaml"
        cfg.write_text(
            textwrap.dedent(
                f"""\
                suggest:
                  command: [{json.dumps(sys.executable)}, {json.dumps(str(script))}]
                  timeout: 30
                """
            )
            + extra_config
        )
        monkeypatch.setenv("SPARK_EXPLAIN_CONFIG", str(cfg))
        monkeypatch.delenv("SPARK_EXPLAIN_SUGGEST_COMMAND", raising=False)
        return seen

    return make


def test_suggestion_for_an_unexplained_failure(provider, fixture_path, capsys):
    seen = provider()
    assert main(["--ai", fixture_path("pyspark_udf_error.log")]) == 0
    out = capsys.readouterr().out
    assert "AI SUGGESTION  (command provider, confidence: high)" in out
    assert "Not from the catalog: check it before acting." in out
    assert "    1. Return None when the value is not numeric." in out
    assert "    > ValueError: invalid literal for int() with base 10: 'n/a'" in out
    assert "Quotes not found in the log (ignored)\n    > not in the log at all" in out
    request = json.loads(seen.read_text())
    assert request["root_cause"]["title"] == "ValueError: invalid literal for int() with base 10: 'n/a'"
    assert "10.0.2.8" not in request["excerpt"]  # redacted


def test_no_call_when_the_catalog_explains_it_unless_always(provider, fixture_path, capsys):
    seen = provider()
    main(["--ai", fixture_path("executor_oom.log")])
    assert not seen.exists()
    assert "AI SUGGESTION" not in capsys.readouterr().out
    main(["--ai-always", fixture_path("executor_oom.log")])
    assert seen.exists()
    out = capsys.readouterr().out
    assert out.index("KNOWN ISSUE") < out.index("AI SUGGESTION")
    assert json.loads(seen.read_text())["known_issue"]["id"] == "SPK-MEM-001"


def test_ungrounded_suggestion_is_low_confidence(provider, fixture_path, capsys):
    provider({**ANSWER, "evidence": ["the moon was full"]})
    main(["--ai", fixture_path("pyspark_udf_error.log")])
    out = capsys.readouterr().out
    assert "confidence: low" in out
    assert "treat this suggestion as a guess" in out


def test_json_report_carries_the_suggestion(provider, fixture_path, capsys):
    provider()
    main(["--ai", "-f", "json", fixture_path("pyspark_udf_error.log")])
    doc = json.loads(capsys.readouterr().out)
    s = doc["suggestion"]
    assert s["provider"] == "command" and s["grounded"] is True
    assert s["confidence"] == "high" and s["provider_confidence"] == "high"
    assert s["unsupported_evidence"] == ["not in the log at all"]
    assert doc["status"] == "unexplained"  # a suggestion is not a catalog explanation


def test_provider_failure_keeps_the_report(provider, fixture_path, capsys, tmp_path, monkeypatch):
    provider()
    monkeypatch.setenv("SPARK_EXPLAIN_SUGGEST_COMMAND", "no-such-suggester")
    assert main(["--ai", fixture_path("pyspark_udf_error.log")]) == 0
    captured = capsys.readouterr()
    assert "ROOT CAUSE" in captured.out and "AI SUGGESTION" not in captured.out
    assert captured.err.strip() == "spark-explain: no suggestion: suggestion command not found: no-such-suggester"


def test_no_command_configured(fixture_path, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("SPARK_EXPLAIN_CONFIG", str(tmp_path / "missing.yaml"))
    monkeypatch.delenv("SPARK_EXPLAIN_SUGGEST_COMMAND", raising=False)
    main(["--ai", fixture_path("pyspark_udf_error.log")])
    assert "no suggestion command is configured" in capsys.readouterr().err


def test_without_the_flag_nothing_is_sent(provider, fixture_path, capsys):
    seen = provider()
    main([fixture_path("pyspark_udf_error.log")])
    assert not seen.exists()


def test_extra_redaction_patterns_from_config(provider, fixture_path, capsys):
    seen = provider(extra_config="redact:\n  patterns: ['finance\\.payments']\n")
    main(["--ai", fixture_path("pyspark_udf_error.log")])
    excerpt = json.loads(seen.read_text())["excerpt"]
    assert "finance.payments" not in excerpt and "saveAsTable(\"<redacted>\")" in excerpt


@pytest.mark.parametrize(
    "text, message",
    [
        ("suggest: [1]\n", "'suggest' must be a mapping"),
        ("suggest:\n  timeout: -1\n", "positive number"),
        ("suggest:\n  command: 5\n", "'suggest.command' must be"),
        ("redact:\n  patterns: x\n", "'redact.patterns' must be a list"),
        ("suggest: {command: [a\n", "not valid YAML"),
    ],
)
def test_config_errors(tmp_path, text, message):
    path = tmp_path / "c.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_config_command_as_a_string_and_env_override(tmp_path, monkeypatch):
    path = tmp_path / "c.yaml"
    path.write_text("suggest:\n  command: 'my-tool --json --model \"small one\"'\n")
    monkeypatch.delenv("SPARK_EXPLAIN_SUGGEST_COMMAND", raising=False)
    assert load_config(path).command == ["my-tool", "--json", "--model", "small one"]
    monkeypatch.setenv("SPARK_EXPLAIN_SUGGEST_COMMAND", "other --x")
    assert load_config(path).command == ["other", "--x"]


class _EntryPoint:
    def __init__(self, name, factory):
        self.name, self._factory = name, factory

    def load(self):
        return self._factory


def test_plugin_providers(monkeypatch, tmp_path):
    class Echo:
        name = "echo"

        def __init__(self, options):
            self.options = options

        def suggest(self, request):
            raise NotImplementedError

    monkeypatch.setattr(plugins, "entry_points", lambda group: [_EntryPoint("echo", Echo)])
    cfg = load_config(tmp_path / "none.yaml")
    cfg.provider, cfg.options = "echo", {"url": "http://localhost:1"}
    provider = plugins.get_provider(cfg)
    assert provider.name == "echo" and provider.options == {"url": "http://localhost:1"}
    assert plugins.available_plugins() == ["echo"]

    cfg.provider = "missing"
    with pytest.raises(ProviderError, match="unknown suggestion provider 'missing'; available: command, echo"):
        plugins.get_provider(cfg)


def test_broken_plugin_is_reported(monkeypatch, tmp_path):
    def broken(options):
        raise RuntimeError("no GPU")

    monkeypatch.setattr(plugins, "entry_points", lambda group: [_EntryPoint("local", broken)])
    cfg = load_config(tmp_path / "none.yaml")
    cfg.provider = "local"
    with pytest.raises(ProviderError, match="could not start provider 'local': no GPU"):
        plugins.get_provider(cfg)


def test_dry_run_prints_the_request_and_sends_nothing(provider, fixture_path, capsys):
    seen = provider()
    assert main(["--dry-run", fixture_path("yarn_memory_kill.log")]) == 0
    captured = capsys.readouterr()
    assert not seen.exists()
    doc = json.loads(captured.out)
    assert set(doc) == {"instructions", "answer_schema", "root_cause", "known_issue", "excerpt"}
    assert "ip-10-0-1-5" not in captured.out
    assert captured.err.startswith("spark-explain: dry run - nothing was sent. ")
    assert "of 11 lines would be sent; redacted: " in captured.err
    assert "aws_host" in captured.err


def test_dry_run_matches_what_is_sent(provider, fixture_path, capsys):
    seen = provider()
    main(["--dry-run", fixture_path("pyspark_udf_error.log")])
    shown = json.loads(capsys.readouterr().out)
    main(["--ai", fixture_path("pyspark_udf_error.log")])
    assert json.loads(seen.read_text()) == shown


def test_dry_run_without_a_failure(fixture_path, capsys):
    assert main(["--dry-run", fixture_path("clean_run.log")]) == 2
    assert "nothing to send" in capsys.readouterr().err


def test_dry_run_needs_no_provider(fixture_path, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("SPARK_EXPLAIN_CONFIG", str(tmp_path / "missing.yaml"))
    monkeypatch.delenv("SPARK_EXPLAIN_SUGGEST_COMMAND", raising=False)
    assert main(["--dry-run", fixture_path("executor_oom.log")]) == 0
    assert json.loads(capsys.readouterr().out)["known_issue"]["id"] == "SPK-MEM-001"
