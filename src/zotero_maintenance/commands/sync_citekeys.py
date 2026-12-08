"""Check that citation keys in local .bib files agree with the keys pinned in Zotero.

Zotero is the source of truth. The command only reports: it never edits a .bib file. Where a
key differs it writes a rename list (old key in the .bib file, new key in Zotero) to apply there.
Exit status is 1 when anything is out of sync, so it can gate a scheduled run.
"""

from __future__ import annotations

from ..client import Zotero
from ..util import output_path, rule, write_csv
from .pin_citekeys import SKIP, load_entries, match

FIELDS = ["status", "source", "key", "current_key", "title", "year", "matched_by"]
LABEL = {
    "in sync": "in sync",
    "pin": "not yet pinned in Zotero (run pin-citekeys)",
    "differs": "key differs from the one pinned in Zotero (rename in the .bib)",
    "no match": "not found in Zotero",
}


def run(zot: Zotero, args) -> int:
    bibs = args.bib or args.config_bibs
    if not bibs:
        print("No .bib files: pass them as arguments or list them as `bibs` in the config file.")
        return 2
    entries = load_entries(bibs)
    print(f"{len(entries)} entries from {', '.join(p.name for p in bibs)}")
    items = [i for i in zot.items(top=True) if i["data"]["itemType"] not in SKIP]
    rows = match(items, entries)

    def kind(r):
        return r["status"] if r["status"] in LABEL else "other"

    rule("KEY SYNC")
    for k in (*LABEL, "other"):
        n = sum(kind(r) == k for r in rows)
        if n:
            print(f"  {n:4d}  {LABEL.get(k, 'could not be matched cleanly (see CSV)')}")
    bad = [r for r in rows if kind(r) not in ("in sync", "pin")]
    path = write_csv(output_path(args.out_dir, "sync_citekeys", ".csv"), rows, FIELDS)
    print(f"\nReport saved to {path}")
    renames = [r for r in rows if r["status"] == "differs"]
    if renames:
        print("\nRename in the .bib files (old -> Zotero):")
        for r in renames[:30]:
            print(f"  {r['source']}: {r['key']} -> {r['current_key']}")
    return 1 if bad or any(r["status"] == "pin" for r in rows) else 0
