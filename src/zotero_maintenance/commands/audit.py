"""Read-only report on the collection structure: hierarchy, empty collections, overlap."""

from __future__ import annotations

from collections import Counter, defaultdict

from ..client import Zotero
from ..util import (
    first_author,
    item_doi,
    normalise_title,
    output_path,
    write_csv,
    year,
)

SEP = "=" * 65
DUPLICATE_FIELDS = ["matched_by", "value", "key", "first_author", "year", "title", "doi"]
MAX_DUPLICATE_GROUPS = 40


def _title_and_year(data: dict) -> str:
    title = normalise_title(data.get("title"))
    return f"{title} ({year(data) or 'no year'})" if title else ""


def duplicate_groups(items: list[dict]) -> list[tuple[str, str, list[dict]]]:
    """Group top-level items that are probably the same work.

    A shared DOI is the same record twice. A shared normalised title only counts when the year
    agrees too: reprints, corrections and chapters of one book reuse a title legitimately. Each
    item is reported once, under its DOI group first, so one pair cannot show up twice.
    """
    groups: list[tuple[str, str, list[dict]]] = []
    grouped: set[str] = set()
    for kind, key_func in (("DOI", lambda d: item_doi(d)), ("title", _title_and_year)):
        buckets: dict[str, list[dict]] = defaultdict(list)
        for item in items:
            if item["key"] in grouped:
                continue
            if value := key_func(item["data"]):
                buckets[value].append(item)
        for value, members in buckets.items():
            if len(members) > 1:
                groups.append((kind, value, members))
                grouped.update(m["key"] for m in members)
    groups.sort(key=lambda g: (-len(g[2]), g[0], g[1]))
    return groups


def build_tree(collections: list[dict]):
    by_key = {c["key"]: c for c in collections}
    children: dict[str, list[str]] = defaultdict(list)
    roots: list[str] = []
    for c in collections:
        parent = c["data"].get("parentCollection")
        if parent and parent in by_key:
            children[parent].append(c["key"])
        else:
            roots.append(c["key"])
    return by_key, children, roots


def tree_lines(by_key, children, roots, counts) -> list[str]:
    def name(k):
        return by_key[k]["data"]["name"].lower()

    lines: list[str] = []

    def walk(key: str, depth: int) -> None:
        n = counts.get(key, 0)
        prefix = "  " * depth + ("└─ " if depth else "")
        marker = "  *** EMPTY ***" if n == 0 and not children[key] else ""
        lines.append(f"{prefix}{by_key[key]['data']['name']}  [{n} items]{marker}")
        for child in sorted(children[key], key=name):
            walk(child, depth + 1)

    for root in sorted(roots, key=name):
        walk(root, 0)
    return lines


def run(zot: Zotero, args) -> int:
    print(f"Library: {zot.username} (ID {zot.user_id})")
    print("Fetching collections...")
    collections = zot.collections()
    # meta.numItems is the collection's item count, so no per-collection requests are needed
    counts = {c["key"]: c.get("meta", {}).get("numItems", 0) for c in collections}
    by_key, children, roots = build_tree(collections)
    print(f"  {len(collections)} collections")

    # A collection is empty only if it has no items and no sub-collections
    empty = [c for c in collections if counts[c["key"]] == 0 and not children[c["key"]]]

    def parent_name(c):
        p = c["data"].get("parentCollection")
        return by_key[p]["data"]["name"] if p and p in by_key else "(top level)"

    print("Fetching top-level items to check collection membership...")
    items = zot.items(top=True)
    in_many = {
        i["key"]: i["data"]["collections"]
        for i in items
        if len(i["data"].get("collections", [])) > 1
    }
    unfiled = sum(1 for i in items if not i["data"].get("collections"))
    combos: Counter[tuple[str, ...]] = Counter()
    for cols in in_many.values():
        names = tuple(sorted(by_key[k]["data"]["name"] for k in cols if k in by_key))
        if names:
            combos[names] += 1

    dups = duplicate_groups(items)
    out: list[str] = [f"Zotero audit report — {zot.username}", ""]
    out += ["COLLECTION HIERARCHY", SEP, *tree_lines(by_key, children, roots, counts), ""]
    out += [f"EMPTY COLLECTIONS ({len(empty)}) — no items and no sub-collections", SEP]
    out += [
        f"  {c['data']['name']}  [in: {parent_name(c)}]"
        for c in sorted(empty, key=lambda c: c["data"]["name"].lower())
    ] or ["  None"]
    out += ["", f"ITEMS IN MORE THAN ONE COLLECTION ({len(in_many)})", SEP]
    out += ["Most common combinations (top 30):"]
    out += [f"  {n:4d}  {'  &  '.join(names)}" for names, n in combos.most_common(30)] or ["  None"]
    out += [
        "",
        f"POSSIBLE DUPLICATES ({len(dups)} groups, {sum(len(g[2]) for g in dups)} items)",
        SEP,
        "  Same DOI, or same title and year. Nothing is changed here.",
    ]
    for kind, value, members in dups[:MAX_DUPLICATE_GROUPS]:
        out.append(f"  [{kind}] {value}  ({len(members)} items)")
        for i in sorted(members, key=lambda m: m["key"]):
            d = i["data"]
            out.append(
                f"     {i['key']}  {first_author(d) or '?':18s} {year(d):4s}  "
                f"{d.get('title', '')[:70]}"
            )
    if len(dups) > MAX_DUPLICATE_GROUPS:
        out.append(f"  ... and {len(dups) - MAX_DUPLICATE_GROUPS} more groups (see the CSV)")
    if not dups:
        out.append("  None")
    out += ["", "SUMMARY", SEP]
    out += [
        f"  Collections:                {len(collections)}",
        f"  Empty collections:          {len(empty)}",
        f"  Top-level items:            {len(items)}",
        f"  Items in no collection:     {unfiled}",
        f"  Items in several:           {len(in_many)}",
        f"  Duplicate groups:           {len(dups)}",
    ]

    text = "\n".join(out) + "\n"
    if not args.quiet:
        print()
        print(text)
    path = output_path(args.out_dir, "audit_report", ".txt")
    path.write_text(text, encoding="utf-8")
    print(f"Report saved to {path}")
    rows = [
        {
            "matched_by": kind,
            "value": value,
            "key": i["key"],
            "first_author": first_author(i["data"]),
            "year": year(i["data"]),
            "title": i["data"].get("title", ""),
            "doi": item_doi(i["data"]),
        }
        for kind, value, members in dups
        for i in members
    ]
    if rows:
        csv_path = write_csv(
            output_path(args.out_dir, "audit_duplicates", ".csv"), rows, DUPLICATE_FIELDS
        )
        print(f"Duplicates saved to {csv_path}")
    return 0
