"""Command-line entry point: ``spark-explain [LOG ...]``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .analysis import Analysis, analyze
from .batch import analyze_each, render_each_json, render_each_markdown, render_each_text
from .catalog import CATEGORIES, ID_PATTERN, CatalogError, load_catalog, load_folder
from .catalog_view import (
    REFERENCE_PATH,
    close_ids,
    entry_yaml,
    find_entries,
    render_entry,
    render_entry_json,
    render_list,
    render_list_json,
    render_reference,
)
from .config import ConfigError, load_config
from .draft import DraftError, draft_entry
from .excerpt import build_excerpt
from .ingest import KEEP_ALL_LINES, read_inputs
from .matcher import explain
from .report import render_json, render_text
from .report_html import render_each_html, render_html
from .report_markdown import render_markdown
from .redact import Redactor
from .selftest import FAILED, OK, SKIPPED, check_catalog
from .suggest import ProviderError, build_request
from .suggest.evidence import Checked, check_evidence
from .suggest.plugins import get_provider

PROG = "spark-explain"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_FAILURE = 2

CATALOG_ENV = "SPARK_EXPLAIN_CATALOG"


class UsageError(Exception):
    """A problem with the command line or its inputs; reported in one line, exit status 1."""


class _Parser(argparse.ArgumentParser):
    """argparse exits with 2 on bad options, which here means "no failure found"."""

    def error(self, message: str):  # type: ignore[override]
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, f"{self.prog}: error: {message}\n")


def _non_negative(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}") from None
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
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
        choices=("text", "json", "markdown", "html"),
        default="text",
        help="report format (default: text); markdown suits pull requests and CI job summaries, "
        "html is a self-contained page (a dashboard with --each)",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="FILE",
        help="write the report to FILE instead of standard output",
    )
    _add_catalog_option(parser)
    parser.add_argument(
        "--each",
        action="store_true",
        help="analyse every log on its own (each file, each YARN container) and print a summary table",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=5,
        metavar="N",
        help="how many other findings to list after the root cause (default: 5)",
    )
    parser.add_argument(
        "--keep-lines",
        type=_non_negative,
        default=KEEP_ALL_LINES,
        metavar="N",
        help=f"keep every line of the first N lines of each log; after that, skip routine INFO and DEBUG "
        f"lines that cannot be evidence, so memory stays bounded (default: {KEEP_ALL_LINES:,}; 0 keeps all)",
    )
    ai = parser.add_argument_group(
        "suggestions",
        "ask a configured provider to suggest a cause; only a short, redacted excerpt is sent",
    )
    ai.add_argument(
        "--ai",
        action="store_true",
        help="ask for a suggestion when no catalog entry explains the root cause",
    )
    ai.add_argument("--ai-always", action="store_true", help="ask even when a catalog entry matches")
    ai.add_argument(
        "--dry-run",
        action="store_true",
        help="print the exact request a provider would receive, and send nothing",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    parser.epilog = (
        "exit status: 0 a failure was found (explained or not), 1 usage or read error, "
        "2 no failure found in the logs. "
        "Run 'spark-explain catalog check' to test catalog entries, "
        "'spark-explain catalog new LOG' to draft one."
    )
    return parser


def _add_catalog_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--catalog",
        action="append",
        default=[],
        metavar="DIR",
        help=f"extra folder of catalog entries (repeatable; also read from ${CATALOG_ENV}, "
        "separated like PATH); entries replace built-in ones with the same id",
    )


def catalog_dirs(cli_dirs: list[str]) -> list[str]:
    from_env = [d for d in os.environ.get(CATALOG_ENV, "").split(os.pathsep) if d]
    return from_env + list(cli_dirs)


def build_catalog_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog=f"{PROG} catalog", description="Work with the catalog of known failures.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    check = sub.add_parser("check", help="load every entry and check each one explains its own example log")
    _add_catalog_option(check)
    check.add_argument(
        "--extra-only",
        action="store_true",
        help="check only the entries from --catalog folders (they are still matched against the whole catalog)",
    )
    check.add_argument(
        "--strict",
        action="store_true",
        help="also check how each entry is written: no TODO text, every extracted value used, two or more "
        "fixes, https docs links, and an example with no emails, keys or credentials",
    )
    listing = sub.add_parser(
        "list",
        help="list the entries, by category or by words they contain",
        description="List catalog entries. Words narrow the list to entries whose id, title, explanation, "
        "causes or fixes contain every word.",
    )
    listing.add_argument("words", nargs="*", metavar="WORD", help="only entries that contain every word")
    listing.add_argument("--category", choices=CATEGORIES, help="only entries in this category")
    listing.add_argument("-f", "--format", choices=("text", "json"), default="text", help="output format")
    _add_catalog_option(listing)
    show = sub.add_parser(
        "show",
        help="show one entry: what it matches, its explanation, causes, fixes and example",
    )
    show.add_argument("id", metavar="ID", help="entry id, such as SPK-MEM-001")
    show.add_argument(
        "-f",
        "--format",
        choices=("text", "json", "yaml"),
        default="text",
        help="output format; yaml prints the entry's file as written, to copy as a starting point",
    )
    _add_catalog_option(show)
    docs = sub.add_parser(
        "docs",
        help="write the catalog reference in Markdown",
        description=f"Write every entry as Markdown, grouped by category. The repository keeps this at "
        f"{REFERENCE_PATH}, and a test fails when it is out of date.",
    )
    docs.add_argument("-o", "--output", metavar="FILE", help="write to FILE instead of standard output")
    _add_catalog_option(docs)
    new = sub.add_parser(
        "new",
        help="draft an entry for the root cause of a log, to fill in and add to a catalog folder",
        description="Draft a catalog entry from a log: match rules, a guessed category and a redacted example. "
        "The title, explanation, causes and fixes are left for you to write.",
    )
    new.add_argument("logs", nargs="*", metavar="LOG", help="log files or folders; '-' or nothing for standard input")
    new.add_argument("--id", help="entry id (default: the next free SPK-TEAM-NNN)")
    new.add_argument("--category", choices=CATEGORIES, help="entry category (default: a guess)")
    new.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="write the entry to this file, or to <id>.yaml in this folder (default: standard output)",
    )
    _add_catalog_option(new)
    return parser


def catalog_main(argv: list[str]) -> int:
    args = build_catalog_parser().parse_args(argv)
    if args.command == "new":
        return new_entry_main(args)
    dirs = catalog_dirs(args.catalog)
    try:
        catalog = load_catalog(dirs)
        only = {e.id for d in dirs for e in load_folder(d)} if getattr(args, "extra_only", False) else None
    except CatalogError as exc:
        print(f"{PROG}: error: bad catalog entry: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.command == "list":
        entries = find_entries(catalog, args.words, args.category)
        sys.stdout.write(render_list_json(entries) if args.format == "json" else render_list(entries, len(catalog)))
        return EXIT_OK
    if args.command == "show":
        return show_entry(catalog, args.id.upper(), args.format)
    if args.command == "docs":
        return EXIT_OK if write_report(render_reference(catalog, CATEGORIES), args.output) else EXIT_ERROR
    results = check_catalog(catalog, only, strict=args.strict)
    for r in results:
        note = f"  {r.problem}" if r.problem else ""
        print(f"{r.outcome:<5} {r.entry.id}  {r.entry.title}{note}")
    failed = sum(r.outcome == FAILED for r in results)
    skipped = sum(r.outcome == SKIPPED for r in results)
    print(f"{len(results)} entries: {len(results) - failed - skipped} ok, {failed} failed, {skipped} without an example")
    return EXIT_ERROR if failed else EXIT_OK


def show_entry(catalog, entry_id: str, fmt: str) -> int:
    entry = catalog.get(entry_id)
    if entry is None:
        close = close_ids(catalog, entry_id)
        hint = f"; did you mean {' or '.join(close)}?" if close else "; see spark-explain catalog list"
        print(f"{PROG}: error: no catalog entry {entry_id}{hint}", file=sys.stderr)
        return EXIT_ERROR
    if fmt == "json":
        sys.stdout.write(render_entry_json(entry))
    elif fmt == "yaml":
        sys.stdout.write(entry_yaml(entry))
    else:
        sys.stdout.write(render_entry(entry))
    return EXIT_OK


def new_entry_main(args: argparse.Namespace) -> int:
    if args.id is not None and not ID_PATTERN.match(args.id):
        print(f"{PROG}: error: id {args.id!r} must look like SPK-TEAM-001", file=sys.stderr)
        return EXIT_ERROR
    try:
        logs = read_inputs(check_inputs(args.logs))
        catalog = load_catalog(catalog_dirs(args.catalog))
        redactor = Redactor(load_config().redact_patterns)
    except UsageError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except OSError as exc:
        print(f"{PROG}: error: cannot read {exc.filename or 'input'}: {exc.strerror or exc}", file=sys.stderr)
        return EXIT_ERROR
    except CatalogError as exc:
        print(f"{PROG}: error: bad catalog entry: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except (ConfigError, ValueError) as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    analysis = analyze(logs)
    explained = explain(analysis, catalog, limit=1)
    best = explained[0].best if explained else None
    try:
        draft = draft_entry(
            analysis, catalog, best.entry if best else None, entry_id=args.id, category=args.category,
            redactor=redactor,
        )
    except DraftError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return EXIT_NO_FAILURE
    except CatalogError as exc:  # a bug in the draft, not in the user's input
        print(f"{PROG}: error: could not draft a valid entry: {exc}", file=sys.stderr)
        return EXIT_ERROR

    if args.output:
        target = Path(args.output)
        if target.is_dir():
            target = target / f"{draft.entry_id}.yaml"
        if target.exists():
            print(f"{PROG}: error: {target} already exists", file=sys.stderr)
            return EXIT_ERROR
        target.write_text(draft.text, encoding="utf-8")
        print(f"{PROG}: wrote {target}", file=sys.stderr)
    else:
        sys.stdout.write(draft.text)
    if draft.already is not None:
        print(
            f"{PROG}: note: {draft.already.id} ({draft.already.title}) already explains this failure",
            file=sys.stderr,
        )
    if draft.check.outcome == OK:
        print(f"{PROG}: the draft explains its own example", file=sys.stderr)
    else:
        print(f"{PROG}: warning: {draft.check.problem}; adjust the match rules", file=sys.stderr)
    return EXIT_OK


def check_inputs(logs: list[str]) -> list[str]:
    """Return the inputs to read, defaulting to standard input, or raise UsageError."""
    if not logs:
        return ["-"]
    for name in logs:
        if name != "-" and not Path(name).exists():
            raise UsageError(f"no such file or folder: {name}")
    return logs


def dry_run(analysis, explained) -> int:
    """Show what --ai would send: the request document, and a count of what was redacted."""
    if analysis.root_cause is None:
        print(f"{PROG}: no failure found, so there is nothing to send", file=sys.stderr)
        return EXIT_NO_FAILURE
    try:
        config = load_config()
        redactor = Redactor(config.redact_patterns)
    except (ConfigError, ValueError) as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    excerpt = build_excerpt(analysis, redactor)
    request = build_request(analysis, explained, excerpt, redactor)
    sys.stdout.write(json.dumps(request.payload(), indent=2, ensure_ascii=False) + "\n")
    hidden = ", ".join(f"{n} {name}" for name, n in sorted(excerpt.redactions.items())) or "nothing"
    print(
        f"{PROG}: dry run - nothing was sent. {len(excerpt)} of {analysis.line_count} lines "
        f"would be sent; redacted: {hidden}.",
        file=sys.stderr,
    )
    return EXIT_OK


def write_report(text: str, output: str | None) -> bool:
    """Print the report, or write it to ``output``; False (after saying why) when that fails."""
    if not output:
        sys.stdout.write(text)
        return True
    try:
        Path(output).write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"{PROG}: error: cannot write {output}: {exc.strerror or exc}", file=sys.stderr)
        return False
    print(f"{PROG}: wrote {output}", file=sys.stderr)
    return True


def each_main(args: argparse.Namespace, logs, catalog) -> int:
    results = analyze_each(logs, catalog)
    if args.format == "json":
        text = render_each_json(results)
    elif args.format == "markdown":
        text = render_each_markdown(results)
    elif args.format == "html":
        text = render_each_html(results)
    else:
        text = render_each_text(results)
    if not write_report(text, args.output):
        return EXIT_ERROR
    return EXIT_OK if any(r.root is not None for r in results) else EXIT_NO_FAILURE


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["catalog"]:  # a log file called "catalog" can be given as ./catalog
        return catalog_main(argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.each and (args.ai or args.ai_always or args.dry_run):
        parser.error("--each cannot be combined with --ai, --ai-always or --dry-run")
    try:
        names = check_inputs(args.logs)
        logs = read_inputs(names, keep_all=args.keep_lines)
    except UsageError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except OSError as exc:
        print(f"{PROG}: error: cannot read {exc.filename or 'input'}: {exc.strerror or exc}", file=sys.stderr)
        return EXIT_ERROR
    try:
        catalog = load_catalog(catalog_dirs(args.catalog))
    except CatalogError as exc:
        print(f"{PROG}: error: bad catalog entry: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.each:
        return each_main(args, logs, catalog)
    analysis = analyze(logs)
    explained = explain(analysis, catalog, limit=max(args.top, 0) + 1)

    if args.dry_run:
        return dry_run(analysis, explained)

    suggestion: Checked | None = None
    provider_name = ""
    wants = args.ai_always or (args.ai and explained and explained[0].best is None)
    if wants and analysis.root_cause is not None:
        try:
            config = load_config()
            redactor = Redactor(config.redact_patterns)
            provider = get_provider(config)
            excerpt = build_excerpt(analysis, redactor)
            answer = provider.suggest(build_request(analysis, explained, excerpt, redactor))
            suggestion, provider_name = check_evidence(answer, excerpt), provider.name
        except (ConfigError, ProviderError, ValueError) as exc:
            # The catalog report is still useful; say why there is no suggestion.
            print(f"{PROG}: no suggestion: {exc}", file=sys.stderr)

    if args.format == "json":
        text = render_json(analysis, explained, suggestion, provider_name)
    elif args.format == "markdown":
        text = render_markdown(analysis, explained, top=max(args.top, 0), suggestion=suggestion, provider=provider_name)
    elif args.format == "html":
        text = render_html(analysis, explained, top=max(args.top, 0))
    else:
        text = render_text(analysis, explained, top=max(args.top, 0), suggestion=suggestion, provider=provider_name)
    if not write_report(text, args.output):
        return EXIT_ERROR
    return EXIT_OK if analysis.root_cause else EXIT_NO_FAILURE
