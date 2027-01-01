import json
import subprocess
import sys
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "providers" / "prompt_cli.py"

REQUEST = {
    "instructions": "Explain it.",
    "answer_schema": {"type": "object"},
    "root_cause": {"type": "ValueError"},
    "known_issue": None,
    "excerpt": "job.log:3| ValueError: bad",
}


def test_prompt_cli_adapter_builds_a_prompt_and_returns_the_json(tmp_path):
    fake = tmp_path / "fake_cli.py"
    fake.write_text(
        "import json, sys\nprompt = sys.stdin.read()\n"
        "assert 'Log excerpt:' in prompt and 'ValueError: bad' in prompt\n"
        "print('Sure! Here it is:')\n"
        "print(json.dumps({'summary': 's', 'cause': 'c', 'fixes': ['f'], 'confidence': 'low', 'evidence': []}))\n"
    )
    out = subprocess.run(
        [sys.executable, str(EXAMPLE), "--", sys.executable, str(fake)],
        input=json.dumps(REQUEST), capture_output=True, text=True, check=True,
    )
    assert json.loads(out.stdout)["summary"] == "s"


def test_prompt_cli_adapter_usage():
    out = subprocess.run([sys.executable, str(EXAMPLE)], input="{}", capture_output=True, text=True)
    assert out.returncode == 2 and "usage:" in out.stderr
