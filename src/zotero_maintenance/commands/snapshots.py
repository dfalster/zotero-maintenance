"""Find web-page snapshots (saved HTML) and optionally delete them."""

from __future__ import annotations

from ..client import Zotero
from ..util import choose, confirm, first_author, output_path, rule, write_csv, year

FIELDS = [
    "snapshot_key",
    "title",
    "url",
    "parent_key",
    "parent_title",
    "first_author",
    "year",
    "parent_has_pdf",
]


def run(zot: Zotero, args) -> int:
    print("Fetching attachments...")
    attachments = zot.items(itemType="attachment")
    snapshots = [
        a
        for a in attachments
        if a["data"].get("linkMode") == "imported_url"
        and a["data"].get("contentType") == "text/html"
    ]
    print(f"  Attachments: {len(attachments)}")
    print(f"  Snapshots:   {len(snapshots)}")
    if not snapshots:
        return 0

    parents = {
        p["key"]: p["data"]
        for p in zot.items_by_key(
            a["data"]["parentItem"] for a in snapshots if a["data"].get("parentItem")
        )
    }
    with_pdf = {
        a["data"]["parentItem"]
        for a in attachments
        if a["data"].get("contentType") == "application/pdf" and a["data"].get("parentItem")
    }

    rows = []
    for a in snapshots:
        pk = a["data"].get("parentItem", "")
        p = parents.get(pk, {})
        rows.append(
            {
                "snapshot_key": a["key"],
                "title": a["data"].get("title", ""),
                "url": a["data"].get("url", ""),
                "parent_key": pk,
                "parent_title": p.get("title", "[no parent]"),
                "first_author": first_author(p),
                "year": year(p),
                "parent_has_pdf": "yes" if pk in with_pdf else "no",
            }
        )
    rows.sort(key=lambda r: (r["first_author"].lower(), r["year"]))
    only = [r for r in rows if r["parent_has_pdf"] == "no"]
    redundant = [r for r in rows if r["parent_has_pdf"] == "yes"]

    rule("SNAPSHOTS")
    print(f"  Parent also has a PDF (redundant): {len(redundant)}")
    print(f"  Snapshot is the only attachment:   {len(only)}")
    for r in only[:10]:
        print(f"     {r['first_author'] or '?':20s}  {r['year']:4s}  {r['parent_title'][:45]}")
    if len(only) > 10:
        print(f"     ... and {len(only) - 10} more (see CSV)")

    path = write_csv(output_path(args.out_dir, "snapshots", ".csv"), rows, FIELDS)
    print(f"\n  Full list saved to {path}")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0

    rule("DELETE OPTIONS")
    print(f"  1. Delete snapshots whose parent also has a PDF  ({len(redundant)})")
    print(f"  2. Delete all snapshots                          ({len(rows)})")
    print("  3. Cancel")
    choice = args.which or choose("\nEnter 1, 2 or 3: ", ["1", "2", "3"])
    to_delete = {"1": redundant, "2": rows}.get(choice)
    if not to_delete:
        print("Nothing deleted.")
        return 0

    print(f"\nAbout to permanently delete {len(to_delete)} snapshots (and their stored files).")
    if not confirm("delete snapshots", args.yes):
        return 1
    n = zot.delete_items([r["snapshot_key"] for r in to_delete])
    print(f"Deleted {n} snapshots.")
    return 0
