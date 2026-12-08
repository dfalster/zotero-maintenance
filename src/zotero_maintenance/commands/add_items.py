"""Create items from a JSON file of Zotero item records, skipping ones already present."""

from __future__ import annotations

import json

from ..client import Zotero
from ..refs import find_in_library, resolve_collection
from ..util import confirm, first_author, item_doi, year


def load_items(path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data["items"] if isinstance(data, dict) else data
    for i, it in enumerate(items):
        if "itemType" not in it or "title" not in it:
            raise SystemExit(f"{path}: item {i} needs at least 'itemType' and 'title'")
        for c in it.get("creators", []):
            c.setdefault("creatorType", "author")
    return items


def run(zot: Zotero, args) -> int:
    items = load_items(args.items)
    print(f"{len(items)} items in {args.items}\n")

    new, existing = [], []
    for it in items:
        hit, how = (None, "")
        if not args.allow_duplicates:
            hit, how = find_in_library(zot, it["title"], item_doi(it), first_author(it))
        label = f"{first_author(it) or '?'} {year(it)}  {it['title'][:55]}"
        if hit:
            existing.append(it)
            print(f"  = already in library ({how}, {hit['key']}): {label}")
        else:
            new.append(it)
            print(f"  + new: {label}")

    print(f"\nNew: {len(new)}  Already present: {len(existing)}")
    if not new:
        return 0

    col_key = None
    if args.collection:
        col_key, name = resolve_collection(
            zot, args.collection, create=args.create and not args.dry_run
        )
        print(f"New items will be filed in '{name}'.")
    if args.dry_run:
        print("Dry run: no changes made.")
        return 0
    if not confirm("add items", args.yes):
        return 1

    if col_key:
        for it in new:
            it["collections"] = sorted({*it.get("collections", []), col_key})
    res = zot.write_items(new)
    for v in res.successful.values():
        print(f"  + {v['key']}  {v['data']['title'][:70]}")
    for i, e in res.failed.items():
        print(f"  ✗ {new[int(i)]['title'][:60]}: {e.get('message')}")
    print(f"\nCreated: {len(res.successful)}  Failed: {len(res.failed)}")
    return 1 if res.failed else 0
