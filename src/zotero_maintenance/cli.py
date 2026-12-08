"""Command-line entry point: ``zotmaint <command> [options]``."""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, config_path, load_config


def _int(text: str, *, low: int, high: int | None = None, phrase: str) -> int:
    """Shared ``type=`` for integer options that have a real range.

    argparse only stores what it is given, so an out-of-range value used to reach the commands
    unchanged: ``--limit 0`` made ``if args.limit`` false (the whole library was processed while
    the user asked for none), ``--limit -3`` sliced from the wrong end, and ``schedule install
    --weekday 7`` wrote a launchd job that never fires.
    """
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{phrase}; got {text!r}") from None
    if n < low or (high is not None and n > high):
        raise argparse.ArgumentTypeError(f"{phrase}; got {n}")
    return n


def positive_int(text: str) -> int:
    return _int(text, low=1, phrase="must be a whole number of 1 or more")


def weekday(text: str) -> int:
    return _int(text, low=0, high=6, phrase="must be 0 (Sunday) to 6 (Saturday)")


def hour(text: str) -> int:
    return _int(text, low=0, high=23, phrase="must be an hour from 0 to 23")


COMMANDS = {
    "whoami": "Show which Zotero account the API key belongs to and what it may do",
    "audit": "Read-only report: collection tree, empty collections, items in several collections",
    "find-dois": "Find missing DOIs on CrossRef and add confident matches",
    "pin-citekeys": "Pin citation keys from .bib files into Extra so Better BibTeX keeps them",
    "backup": "Save a JSON export of the whole library (metadata only)",
    "sync-citekeys": "Check that keys in local .bib files match the keys pinned in Zotero",
    "routine": "Backup, then the steps that only add data, then reports (what the schedule runs)",
    "schedule": "Install, remove or check a weekly macOS job that runs the routine",
    "attach-pdfs": "Match a folder of PDFs to existing items and make a script that attaches them",
    "fix-title-case": "Convert ALL-CAPS titles to sentence case",
    "fill-dates": "Fill empty publication dates from CrossRef (by DOI, else a confident title match)",
    "fill-abstracts": "Fill empty abstracts from OpenAlex (then CrossRef), by DOI",
    "fill-metadata": "Fill missing volume/issue/pages from CrossRef, by DOI",
    "snapshots": "List web-page snapshots and optionally delete them",
    "delete-tags": "Delete named tags, tags matching a pattern, or all tags",
    "check-refs": "Check a CSV of references against the library; optionally file them in a collection",
    "add-items": "Create items from a JSON file, skipping any already in the library",
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="zotmaint", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--out-dir",
        type=Path,
        default=Path("output"),
        help="where reports and CSVs are written (default: ./output)",
    )
    common.add_argument(
        "-n", "--dry-run", action="store_true", help="report what would change, change nothing"
    )
    common.add_argument(
        "-y", "--yes", action="store_true", help="skip the typed confirmation (for scripted use)"
    )

    cmd = {
        name: sub.add_parser(name, parents=[common], help=h, description=h)
        for name, h in COMMANDS.items()
    }

    cmd["audit"].add_argument(
        "-q", "--quiet", action="store_true", help="only write the report file"
    )

    for name in ("find-dois", "fill-metadata", "fill-abstracts", "fill-dates"):
        cmd[name].add_argument(
            "--email", help="contact email for CrossRef's polite pool (default: from config)"
        )
        cmd[name].add_argument(
            "--limit",
            type=positive_int,
            help="only look up the first N items (N must be 1 or more)",
        )
    cmd["pin-citekeys"].add_argument(
        "bib", nargs="+", type=Path, help=".bib file(s) whose keys should be pinned"
    )
    cmd["pin-citekeys"].add_argument(
        "--overwrite", action="store_true", help="replace keys already pinned to something else"
    )
    cmd["sync-citekeys"].add_argument(
        "bib", nargs="*", type=Path, help=".bib file(s); default: `bibs` from the config file"
    )
    sc = cmd["schedule"]
    sc.add_argument("action", choices=["install", "remove", "status"])
    sc.add_argument(
        "--weekday", type=weekday, default=0, help="0 = Sunday (default) ... 6 = Saturday"
    )
    sc.add_argument("--hour", type=hour, default=7, help="hour of the day, 0-23 (default 7)")
    cmd["attach-pdfs"].add_argument("folder", type=Path, help="folder of PDFs")
    cmd["attach-pdfs"].add_argument(
        "--apply",
        action="store_true",
        help="attach through Zotero's local API (Zotero 10+, app running) instead of a script",
    )
    cmd["attach-pdfs"].add_argument(
        "--force", action="store_true", help="also attach to items that already have a PDF"
    )
    cmd["fix-title-case"].add_argument("--only-key", help="fix just this Zotero item key")
    cmd["fill-dates"].add_argument(
        "--doi-only", action="store_true", help="do not search by title when there is no DOI"
    )
    cmd["fill-abstracts"].add_argument(
        "--mark-none",
        action="store_true",
        help="write 'No abstract' where every source has none, so it is not searched again",
    )
    cmd["fill-abstracts"].add_argument(
        "--recheck-none", action="store_true", help="search items marked 'No abstract' again"
    )
    cmd["fill-abstracts"].add_argument(
        "--no-elsevier", action="store_true", help="skip ScienceDirect and Scopus"
    )
    cmd["fill-abstracts"].add_argument(
        "--no-crossref", action="store_true", help="use OpenAlex only (faster)"
    )
    cmd["find-dois"].add_argument(
        "--item-type",
        default="journalArticle",
        help="Zotero item type to check (default: journalArticle)",
    )
    for name in ("find-dois", "snapshots"):
        cmd[name].add_argument(
            "--which", choices=["1", "2", "3"], help="answer the menu non-interactively"
        )

    dt = cmd["delete-tags"]
    dt.add_argument("--tag", action="append", help="tag to delete (repeatable)")
    dt.add_argument("--pattern", action="append", help="glob, e.g. 'ch_*' (repeatable)")
    dt.add_argument("--all", action="store_true", help="delete every tag in the library")

    cr = cmd["check-refs"]
    cr.add_argument(
        "refs", type=Path, help="CSV with a 'title' column; optional label, doi, author, year"
    )
    for c in (cr, cmd["add-items"]):
        c.add_argument("--collection", help="collection key, name, or Parent/Child path")
        c.add_argument(
            "--create", action="store_true", help="create the collection if it is missing"
        )
    ai = cmd["add-items"]
    ai.add_argument("items", type=Path, help="JSON array of Zotero item records")
    ai.add_argument(
        "--allow-duplicates", action="store_true", help="skip the already-in-library check"
    )

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config()
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if getattr(args, "email", "x") is None or args.command in ("routine",):
        args.email = config.email
    args.config_bibs = list(config.bibs)
    args.elsevier_key = config.elsevier_api_key

    from .client import Zotero

    zot = Zotero(config)
    if args.command == "whoami":
        info = zot.key_info()
        print(
            f"User:    {info.get('username')} ({info.get('displayName', '')}), ID {info.get('userID')}"
        )
        print(f"Access:  {info.get('access')}")
        print(f"Config:  {config_path()}")
        return 0

    if args.command == "schedule":
        from .commands import schedule

        return schedule.run(None, args)

    module = importlib.import_module(f".commands.{args.command.replace('-', '_')}", __package__)
    try:
        return module.run(zot, args)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
