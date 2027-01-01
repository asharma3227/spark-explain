#!/usr/bin/env python3
"""Adapter: use any command that reads a prompt on stdin and prints text as a provider.

Many local model runners and chat command-line tools work that way. This
script turns spark-explain's request into one plain-text prompt, runs the
command you give it, and prints the JSON object from its reply:

    suggest:
      command: [python3, /path/to/prompt_cli.py, --, my-model-cli, --some-flag]

Everything after ``--`` is the command to run.
"""

from __future__ import annotations

import json
import subprocess
import sys


def build_prompt(request: dict) -> str:
    parts = [
        request["instructions"],
        "",
        "answer_schema:",
        json.dumps(request["answer_schema"], indent=2),
        "",
        "root_cause:",
        json.dumps(request["root_cause"], indent=2),
    ]
    if request.get("known_issue"):
        parts += ["", "What the catalog already says:", json.dumps(request["known_issue"], indent=2)]
    if request.get("previous_answer_error"):
        parts += ["", request["previous_answer_error"]]
    parts += ["", "Log excerpt:", request["excerpt"]]
    return "\n".join(parts)


def first_json_object(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise SystemExit("the command's reply contains no JSON object")
    return text[start : end + 1]


def main(argv: list[str]) -> int:
    if "--" not in argv or argv.index("--") == len(argv) - 1:
        print("usage: prompt_cli.py -- COMMAND [ARGS...]", file=sys.stderr)
        return 2
    command = argv[argv.index("--") + 1 :]
    request = json.load(sys.stdin)
    reply = subprocess.run(command, input=build_prompt(request), capture_output=True, text=True)
    if reply.returncode != 0:
        sys.stderr.write(reply.stderr)
        return reply.returncode
    print(first_json_object(reply.stdout))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
