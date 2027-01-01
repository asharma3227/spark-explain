"""Command-line entry point: ``spark-explain [LOG ...]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .analysis import Analysis, analyze
from .catalog import CatalogError, load_catalog
from .ingest import read_inputs
from .matcher import Explained, explain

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


def print_root_cause(analysis: Analysis, explained: list[Explained]) -> None:
    root = analysis.root_cause
    if root is None:
        print(f"No failure found in {analysis.line_count} lines.")
        return
    print(f"Root cause: {root.title}")
    seen = f" (seen {root.count} times)" if root.count > 1 else ""
    print(f"  where: {root.line.where}{seen}")
    if len(root.chain) > 1:
        print("  chain: " + " -> ".join(r.short_type for r in root.chain))
    best = explained[0].best if explained else None
    if best is not None:
        print(f"Known issue: {best.entry.id} {best.entry.title}")
        print(f"  {best.explanation}")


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
    print_root_cause(analysis, explain(analysis, catalog))
    return EXIT_OK if analysis.root_cause else EXIT_NO_FAILURE
