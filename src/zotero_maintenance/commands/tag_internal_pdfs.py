"""Tag PDFs held in Zotero's internal storage so ZotMoov can move them to a linked folder."""

from __future__ import annotations

from ..client import Zotero
from ..util import confirm


def has_tag(data: dict, tag: str) -> bool:
    return any(t["tag"] == tag for t in data.get("tags", []))


def run(zot: Zotero, args) -> int:
    tag = args.tag
    print("Fetching attachments...")
    attachments = zot.items(itemType="attachment")
    internal = [
        a
        for a in attachments
        if a["data"].get("contentType") == "application/pdf"
        and a["data"].get("linkMode") == "imported_file"
    ]
    to_tag = [a for a in internal if not has_tag(a["data"], tag)]
    print(f"  PDFs in internal storage:   {len(internal)}")
    print(f"  Already tagged '{tag}':     {len(internal) - len(to_tag)}")
    print(f"  Need tagging:               {len(to_tag)}")

    if not to_tag:
        print("\nNothing to do.")
        return 0
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0

    print(f"\nAbout to add tag '{tag}' to {len(to_tag)} attachments.")
    if not confirm("add tag", args.yes):
        return 1

    updates = [
        {
            "key": a["key"],
            "version": a["version"],
            "tags": [*a["data"].get("tags", []), {"tag": tag}],
        }
        for a in to_tag
    ]
    res = zot.write_items(updates)
    print(
        f"\nTagged: {len(res.successful)}  Unchanged: {len(res.unchanged)}  Failed: {len(res.failed)}"
    )
    for idx, err in res.failed.items():
        print(f"  ✗ {updates[int(idx)]['key']}: {err.get('message')}")
    print(f"\nIn ZotMoov, filter by tag '{tag}' to move these files.")
    print(f"Afterwards remove the tag with:  zotmaint delete-tags --tag {tag}")
    return 1 if res.failed else 0
