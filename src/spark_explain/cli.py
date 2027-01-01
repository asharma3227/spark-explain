"""Command-line entry point: ``spark-explain [LOG ...]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__

PROG = "spark-explain"


class UsageError(Exception):
    """A problem with the command line or its inputs; reported in one line, exit status 1."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Explain why a Spark or PySpark job failed: find the root cause in its log and suggest fixes.",
    )
    parser.add_argument(
        "logs",
        nargs="*",
        metavar="LOG",
        help="log files or folders to read; use '-' (or nothing) for standard input",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    return parser


def check_inputs(logs: list[str]) -> list[str]:
    """Return the inputs to read, defaulting to standard input, or raise UsageError."""
    if not logs:
        return ["-"]
    for name in logs:
        if name != "-" and not Path(name).exists():
            raise UsageError(f"no such file or folder: {name}")
    return logs


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        check_inputs(args.logs)
    except UsageError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return 1
    return 0
