"""Command-line entry point: ``zotmaint <command> [options]``."""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, config_path, load_config

COMMANDS = {
    "whoami": "Show which Zotero account the API key belongs to and what it may do",
    "audit": "Read-only report: collection tree, empty collections, items in several collections",
    "find-dois": "Find missing DOIs on CrossRef and add confident matches",
    "fill-metadata": "Fill missing volume/issue/pages from CrossRef, by DOI",
    "tag-internal-pdfs": "Tag PDFs in Zotero's internal storage (for moving with ZotMoov)",
    "snapshots": "List web-page snapshots and optionally delete them",
    "delete-tags": "Delete named tags, tags matching a pattern, or all tags",
    "check-refs": "Check a CSV of references against the library; optionally file them in a collection",
    "add-items": "Create items from a JSON file, skipping any already in the library",
    "clean-storage": "Remove local storage folders that hold only a full-text cache",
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

    for name in ("find-dois", "fill-metadata"):
        cmd[name].add_argument(
            "--email", help="contact email for CrossRef's polite pool (default: from config)"
        )
        cmd[name].add_argument("--limit", type=int, help="only look up the first N items")
    cmd["find-dois"].add_argument(
        "--item-type",
        default="journalArticle",
        help="Zotero item type to check (default: journalArticle)",
    )
    for name in ("find-dois", "snapshots"):
        cmd[name].add_argument(
            "--which", choices=["1", "2", "3"], help="answer the menu non-interactively"
        )

    cmd["tag-internal-pdfs"].add_argument(
        "--tag", default="to-move", help="tag to add (default: to-move)"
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

    cmd["clean-storage"].add_argument(
        "--data-dir",
        type=Path,
        default=Path("~/Zotero"),
        help="Zotero data directory (default: ~/Zotero)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "clean-storage":
        from .commands import clean_storage

        return clean_storage.run(None, args)

    try:
        config = load_config()
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if hasattr(args, "email") and not args.email:
        args.email = config.email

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

    module = importlib.import_module(f".commands.{args.command.replace('-', '_')}", __package__)
    try:
        return module.run(zot, args)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
