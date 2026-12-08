"""The scheduled routine: a backup, then only the steps that add data, then reports.

Nothing here deletes anything or overwrites a field that already has a value. ``find-dois`` is
report-only, because a wrong DOI is harder to spot than a blank one. Each step's full output goes
to a log file; the terminal gets one summary line per step.
"""

from __future__ import annotations

import contextlib
import io
import re
from argparse import Namespace
from datetime import datetime

from ..client import Zotero
from ..util import output_path
from . import (
    audit,
    backup,
    fill_abstracts,
    fill_dates,
    fill_metadata,
    find_dois,
    pin_citekeys,
    sync_citekeys,
)

SUMMARY = re.compile(
    r"^\s*(Updated|Pinned|Dates found|Abstracts found|High confidence|Saved|Report saved|"
    r"\d+ items are already|Dry run).*",
    re.IGNORECASE,
)


def steps(args, bibs, email):
    common = {"out_dir": args.out_dir, "dry_run": args.dry_run, "yes": True, "email": email}
    yield "backup", backup, Namespace(**common)
    yield "fill-dates", fill_dates, Namespace(**common, limit=None, doi_only=False)
    yield "fill-metadata", fill_metadata, Namespace(**common, limit=None)
    yield (
        "fill-abstracts",
        fill_abstracts,
        Namespace(
            **common,
            limit=None,
            no_crossref=False,
            no_elsevier=False,
            mark_none=True,
            recheck_none=False,
            elsevier_key=args.elsevier_key,
        ),
    )
    # report only: never writes, whatever --dry-run says
    yield (
        "find-dois (report)",
        find_dois,
        Namespace(
            **{**common, "dry_run": True}, limit=None, item_type="journalArticle", which=None
        ),
    )
    if bibs:
        yield "pin-citekeys", pin_citekeys, Namespace(**common, bib=bibs, overwrite=False)
        yield "sync-citekeys", sync_citekeys, Namespace(**common, bib=bibs, config_bibs=bibs)
    yield "audit", audit, Namespace(**common, quiet=True)


KEEP_BACKUPS = 4


def prune_backups(out_dir) -> None:
    """Keep the newest few JSON exports; a weekly 36 MB file would otherwise pile up."""
    for old in sorted(out_dir.glob("zotero-api-export_*.json"))[:-KEEP_BACKUPS]:
        old.unlink()


def run(zot: Zotero, args) -> int:
    log = output_path(args.out_dir, "routine", ".log")
    problems = 0
    with log.open("w", encoding="utf-8") as fh:
        fh.write(f"zotmaint routine {datetime.now():%Y-%m-%d %H:%M}  dry_run={args.dry_run}\n")
        for name, module, ns in steps(args, args.config_bibs, args.email):
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    code = module.run(zot, ns)
            except Exception as e:  # one failing step should not stop the others
                code = 99
                buf.write(f"\nERROR: {type(e).__name__}: {e}\n")
            out = buf.getvalue()
            fh.write(f"\n===== {name} (exit {code}) =====\n{out}")
            note = "; ".join(m.group(0).strip() for m in map(SUMMARY.match, out.splitlines()) if m)
            # sync-citekeys exits 1 when keys are out of sync: a finding, not a failure
            failed = code > 1 or (code == 1 and name != "sync-citekeys")
            problems += failed
            print(f"{'FAIL' if failed else 'ok  '} {name}: {note[:150]}")
    if not args.dry_run:
        prune_backups(args.out_dir)
    print(f"\nLog: {log}")
    return 1 if problems else 0
