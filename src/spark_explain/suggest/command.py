"""The built-in provider: run a command that speaks JSON.

The command gets the request document (see :meth:`Request.payload`) on
standard input and must print one JSON answer on standard output. Anything
can sit behind it - a local model, a wrapper around a hosted service, or a
script that looks things up in a team wiki - as long as it follows that
contract. An answer that fails validation is sent back once with the reason,
which fixes most formatting slips.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import Mapping, Sequence

from .provider import ProviderError, Request
from .schema import AnswerError, Suggestion, extract_json, parse_answer

DEFAULT_TIMEOUT = 120.0


class CommandProvider:
    name = "command"

    def __init__(
        self,
        command: str | Sequence[str],
        *,
        timeout: float = DEFAULT_TIMEOUT,
        retries: int = 1,
        env: Mapping[str, str] | None = None,
    ):
        argv = shlex.split(command) if isinstance(command, str) else list(command)
        if not argv:
            raise ValueError("the suggestion command is empty")
        if timeout <= 0:
            raise ValueError("the suggestion timeout must be positive")
        self.command = argv
        self.timeout = timeout
        self.retries = max(retries, 0)
        self.env = {**os.environ, **env} if env else None

    def _run(self, payload: dict) -> str:
        if shutil.which(self.command[0]) is None and not os.path.isfile(self.command[0]):
            raise ProviderError(f"suggestion command not found: {self.command[0]}")
        try:
            proc = subprocess.run(
                self.command,
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env=self.env,
            )
        except FileNotFoundError:
            raise ProviderError(f"suggestion command not found: {self.command[0]}") from None
        except PermissionError:
            raise ProviderError(f"suggestion command is not executable: {self.command[0]}") from None
        except subprocess.TimeoutExpired:
            raise ProviderError(f"suggestion command timed out after {self.timeout:g} s") from None
        if proc.returncode != 0:
            detail = " ".join(proc.stderr.strip().split())[-300:]
            raise ProviderError(
                f"suggestion command exited with status {proc.returncode}" + (f": {detail}" if detail else "")
            )
        return proc.stdout

    def suggest(self, request: Request) -> Suggestion:
        problem: str | None = None
        for _ in range(self.retries + 1):
            output = self._run(request.payload(previous_error=problem))
            try:
                return parse_answer(extract_json(output))
            except AnswerError as exc:
                problem = str(exc)
        attempts = self.retries + 1
        raise ProviderError(
            f"the suggestion command's answer was rejected {attempts} time{'s' * (attempts > 1)}: {problem}"
        )
