"""Delete named tags (``--tag``), tags matching a pattern, or every tag (``--all``)."""

from __future__ import annotations

import fnmatch

from ..client import Zotero
from ..util import confirm


def run(zot: Zotero, args) -> int:
    if not (args.tag or args.pattern or args.all):
        print("Say which tags to delete: --tag NAME (repeatable), --pattern GLOB, or --all.")
        return 2

    print("Fetching tags...")
    tags = zot.tags()
    counts: dict[str, int] = {}
    for t in tags:  # the same name can appear twice, as a manual and an automatic tag
        counts[t["tag"]] = counts.get(t["tag"], 0) + t.get("meta", {}).get("numItems", 0)
    print(f"  {len(counts)} tags in the library")

    if args.all:
        targets = sorted(counts)
    else:
        targets = sorted(
            {n for n in counts if n in set(args.tag or [])}
            | {n for n in counts for p in (args.pattern or []) if fnmatch.fnmatchcase(n, p)}
        )
        missing = sorted(set(args.tag or []) - set(counts))
        for m in missing:
            print(f"  (no tag named {m!r})")

    if not targets:
        print("No matching tags. Nothing to do.")
        return 0

    print(f"\nTags to delete ({len(targets)}):")
    for name in targets[:30]:
        print(f"  {name}  [{counts[name]} items]")
    if len(targets) > 30:
        print(f"  ... and {len(targets) - 30} more")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0

    phrase = "delete all tags" if args.all else "delete tags"
    print("\nThis removes the tags from every item and cannot be undone.")
    if not confirm(phrase, args.yes):
        return 1
    n = zot.delete_tags(targets)
    print(f"Deleted {n} tags.")
    return 0
