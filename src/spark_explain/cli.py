"""Command-line entry point: ``spark-explain [LOG ...]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .analysis import Analysis, analyze
from .catalog import CatalogError, load_catalog
from .ingest import read_inputs
from .matcher import explain
from .report import render_json, render_text

PROG = "spark-explain"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FAILURE = 2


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
    parser.add_argument(
        "-f",
        "--format",
        choices=("text", "json"),
        default="text",
        help="report format (default: text)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=5,
        metavar="N",
        help="how many other findings to list after the root cause (default: 5)",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    parser.epilog = (
        "exit status: 0 a failure was found (explained or not), 1 usage or read error, "
        "2 no failure found in the logs"
    )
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
        names = check_inputs(args.logs)
        logs = read_inputs(names)
    except UsageError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except OSError as exc:
        print(f"{PROG}: error: cannot read {exc.filename or 'input'}: {exc.strerror or exc}", file=sys.stderr)
        return EXIT_ERROR
    try:
        catalog = load_catalog()
    except CatalogError as exc:
        print(f"{PROG}: error: bad catalog entry: {exc}", file=sys.stderr)
        return EXIT_ERROR
    analysis = analyze(logs)
    explained = explain(analysis, catalog, limit=max(args.top, 0) + 1)
    if args.format == "json":
        sys.stdout.write(render_json(analysis, explained))
    else:
        sys.stdout.write(render_text(analysis, explained, top=max(args.top, 0)))
    return EXIT_OK if analysis.root_cause else EXIT_NO_FAILURE
