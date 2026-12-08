"""Pin citation keys from BibTeX files onto the matching Zotero items.

Better BibTeX treats a ``Citation Key: KEY`` line in an item's Extra field as a pinned key.
Entries are matched to library items by DOI, then by near-identical title; a title match also
needs the year to agree within one year. Other lines in Extra are left as they are.
"""

from __future__ import annotations

import re

from ..bibtex import read_bib
from ..client import Zotero
from ..util import (
    confirm,
    item_doi,
    normalise_doi,
    normalise_title,
    output_path,
    rule,
    title_similarity,
    write_csv,
    year,
)

KEY_LINE = re.compile(r"^Citation Key:[ \t]*(\S*)[ \t]*$", re.IGNORECASE | re.MULTILINE)
FIELDS = ["status", "key", "zotero_key", "current_key", "title", "year", "matched_by", "source"]
SKIP = {"attachment", "note", "annotation"}


def pinned(extra: str | None) -> str:
    m = KEY_LINE.search(extra or "")
    return m.group(1) if m else ""


def with_key(extra: str | None, key: str) -> str:
    extra = extra or ""
    if KEY_LINE.search(extra):
        return KEY_LINE.sub(f"Citation Key: {key}", extra, count=1)
    return f"Citation Key: {key}" + (f"\n{extra}" if extra.strip() else "")


def run(zot: Zotero, args) -> int:
    entries = []
    for path in args.bib:
        for e in read_bib(path):
            e["source"] = path.name
            entries.append(e)
    print(f"{len(entries)} entries from {len(args.bib)} file(s)")

    print("Fetching library items...")
    items = [i for i in zot.items(top=True) if i["data"]["itemType"] not in SKIP]
    by_doi: dict[str, list[dict]] = {}
    by_title: dict[str, list[dict]] = {}
    for i in items:
        if d := item_doi(i["data"]):
            by_doi.setdefault(d, []).append(i)
        by_title.setdefault(normalise_title(i["data"].get("title")), []).append(i)

    rows, claimed = [], {}
    for e in entries:
        item, how = None, ""
        doi = normalise_doi(e.get("doi"))
        if doi and len(by_doi.get(doi, [])) == 1:
            item, how = by_doi[doi][0], "DOI"
        elif doi and len(by_doi.get(doi, [])) > 1:
            how = "ambiguous DOI"
        if item is None and not how and e.get("title"):
            cands = by_title.get(normalise_title(e["title"]), [])
            if not cands:  # allow small differences in punctuation or markup
                cands = [
                    c
                    for c in items
                    if title_similarity(e["title"], c["data"].get("title", "")) >= 0.95
                ]
            ok = [
                c
                for c in cands
                if not (e.get("year") and year(c["data"]))
                or abs(int(e["year"]) - int(year(c["data"]))) <= 1
            ]
            if len(ok) == 1:
                item, how = ok[0], "title"
            elif len(ok) > 1:
                how = "ambiguous title"
        row = {
            "key": e["key"],
            "title": e.get("title", "")[:90],
            "year": e.get("year", ""),
            "source": e["source"],
            "matched_by": how,
        }
        if item is None:
            row["status"] = how or "no match"
        else:
            row["zotero_key"], row["current_key"] = item["key"], pinned(item["data"].get("extra"))
            if row["current_key"] == e["key"]:
                row["status"] = "already pinned"
            elif item["key"] in claimed:
                row["status"] = f"item already matched by {claimed[item['key']]}"
            else:
                row["status"] = "pin" if not row["current_key"] else "change"
                claimed[item["key"]] = e["key"]
            row["_item"] = item
        rows.append(row)

    first: dict[str, str] = {}  # a key shared by several entries goes to the first one listed
    for r in rows:
        if r["status"] in ("pin", "change"):
            if r["key"] in first:
                r["status"] = f"key already used by {first[r['key']]}"
            else:
                first[r["key"]] = r["source"]
    # a key already pinned on a different library item would clash
    taken = {
        pinned(i["data"].get("extra")): i["key"] for i in items if pinned(i["data"].get("extra"))
    }
    for r in rows:
        if (
            r["status"] in ("pin", "change")
            and taken.get(r["key"], r["zotero_key"]) != r["zotero_key"]
        ):
            r["status"] = f"key already pinned on {taken[r['key']]}"

    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"].split(" on ")[0].split(" by ")[0]] = (
            counts.get(r["status"].split(" on ")[0].split(" by ")[0], 0) + 1
        )
    rule("MATCHES")
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {v:4d}  {k}")
    path = write_csv(output_path(args.out_dir, "pin_citekeys", ".csv"), rows, FIELDS)
    print(f"\nReport saved to {path}")

    todo = [r for r in rows if r["status"] in ("pin", "change")]
    for r in [r for r in todo if r["status"] == "change"][:10]:
        print(f"  change: {r['current_key']} -> {r['key']}   {r['title'][:50]}")
    for r in [r for r in rows if r["status"] not in ("pin", "change", "already pinned")][:15]:
        print(f"  skipped ({r['status']}): {r['key']}  {r['title'][:50]}")
    if not todo or args.dry_run:
        if args.dry_run:
            print("\nDry run: no changes made.")
        return 0
    print(f"\nAbout to write Citation Key into Extra on {len(todo)} items.")
    if not confirm("pin keys", args.yes):
        return 1
    updates = [
        {
            "key": r["zotero_key"],
            "version": r["_item"]["version"],
            "extra": with_key(r["_item"]["data"].get("extra"), r["key"]),
        }
        for r in todo
    ]
    res = zot.write_items(updates)
    print(f"Pinned: {len(res.successful)}  Failed: {len(res.failed)}")
    for i, e in list(res.failed.items())[:20]:
        print(f"  ✗ {updates[int(i)]['key']}: {e.get('message')}")
    return 1 if res.failed else 0
