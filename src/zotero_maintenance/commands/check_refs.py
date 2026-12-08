"""Check a list of references against the library, and optionally file the matches
into a collection."""

from __future__ import annotations

from ..client import Zotero
from ..refs import find_in_library, read_refs, resolve_collection
from ..util import confirm, output_path, write_csv

FIELDS = ["label", "title", "doi", "in_library", "matched_by", "zotero_key", "zotero_title"]


def run(zot: Zotero, args) -> int:
    refs = read_refs(args.refs)
    print(f"Checking {len(refs)} references...\n")
    print(f"{'Reference':<42} {'In library':<11} Matched by")
    print("-" * 72)
    for r in refs:
        item, how = find_in_library(zot, r["title"], r.get("doi", ""), r.get("author", ""))
        r.update(
            {
                "in_library": "yes" if item else "no",
                "matched_by": how,
                "zotero_key": item["key"] if item else "",
                "zotero_title": item["data"].get("title", "") if item else "",
                "_item": item,
            }
        )
        print(f"{r['label'][:41]:<42} {r['in_library']:<11} {how}")

    found = [r for r in refs if r["_item"]]
    missing = [r for r in refs if not r["_item"]]
    print(f"\nFound {len(found)}/{len(refs)}")
    if missing:
        print("Missing from the library:")
        for r in missing:
            print(f"  - {r['label']}")
    path = write_csv(output_path(args.out_dir, "check_refs", ".csv"), refs, FIELDS)
    print(f"Results saved to {path}")

    if not args.collection:
        return 0
    key, name = resolve_collection(zot, args.collection, create=args.create and not args.dry_run)
    to_add = [r["_item"] for r in found if key not in r["_item"]["data"].get("collections", [])]
    print(f"\n{len(found) - len(to_add)} already in '{name}'; {len(to_add)} to add.")
    if not to_add or args.dry_run:
        if args.dry_run:
            print("Dry run: no changes made.")
        return 0
    if not confirm("add to collection", args.yes):
        return 1
    updates = [
        {
            "key": i["key"],
            "version": i["version"],
            "collections": [*i["data"].get("collections", []), key],
        }
        for i in to_add
    ]
    res = zot.write_items(updates)
    print(f"Added: {len(res.successful)}  Failed: {len(res.failed)}")
    return 1 if res.failed else 0
