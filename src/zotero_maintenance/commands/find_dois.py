"""Find DOIs for items that lack one by searching CrossRef on title, first author and year.

CrossRef's relevance score is not comparable between queries, so confidence is judged here
from how closely the returned title, first author and year agree with the Zotero record.
"""

from __future__ import annotations

from ..client import Zotero
from ..crossref import CrossRef, summarise
from ..util import (
    choose,
    confirm,
    first_author,
    item_doi,
    normalise_title,
    output_path,
    rule,
    title_similarity,
    write_csv,
    year,
)

FIELDS = [
    "confidence",
    "similarity",
    "author_match",
    "year_match",
    "crossref_score",
    "key",
    "first_author",
    "year",
    "title",
    "cr_doi",
    "cr_author",
    "cr_year",
    "cr_title",
    "doi_already_on",
]

SKIP_TYPES = {"component", "peer-review", "dataset", "grant", "database"}


def grade(sim: float, author_ok: bool, year_ok: bool) -> str:
    if sim >= 0.95 and (author_ok or year_ok) or sim >= 0.9 and author_ok and year_ok:
        return "high"
    if sim >= 0.75:
        return "low"
    return "poor"


def best_match(item_data: dict, candidates: list[dict]) -> dict | None:
    title, author, yr = item_data.get("title", ""), first_author(item_data), year(item_data)
    best = None
    for w in candidates:
        if w.get("type") in SKIP_TYPES:
            continue
        s = summarise(w)
        sim = title_similarity(title, s["title"])
        author_ok = bool(author) and normalise_title(author) == normalise_title(s["author"])
        year_ok = bool(yr and s["year"]) and abs(int(yr) - int(s["year"])) <= 1
        cand = {
            **s,
            "similarity": round(sim, 3),
            "author_match": author_ok,
            "year_match": year_ok,
            "confidence": grade(sim, author_ok, year_ok),
        }
        if best is None or (sim, author_ok, year_ok) > (
            best["similarity"],
            best["author_match"],
            best["year_match"],
        ):
            best = cand
    return best


def run(zot: Zotero, args) -> int:
    cr = CrossRef(email=args.email)
    print(f"Fetching items of type {args.item_type}...")
    items = zot.items(itemType=args.item_type)
    have = {}
    for i in items:
        if d := item_doi(i["data"]):
            have.setdefault(d, i["key"])
    missing = [i for i in items if not item_doi(i["data"]) and i["data"].get("title", "").strip()]
    print(f"  {len(items)} items, {len(missing)} with a title but no DOI")
    if args.limit:
        missing = missing[: args.limit]
        print(f"  (checking the first {len(missing)} only: --limit)")
    if not missing:
        return 0

    print(f"\nSearching CrossRef for {len(missing)} items...")
    rows = []
    for n, item in enumerate(missing, 1):
        d = item["data"]
        m = best_match(d, cr.search(d["title"], first_author(d), year(d)))
        row = {
            "key": item["key"],
            "version": item["version"],
            "first_author": first_author(d),
            "year": year(d),
            "title": d["title"],
        }
        if m:
            row.update(
                {
                    "confidence": m["confidence"],
                    "similarity": m["similarity"],
                    "author_match": m["author_match"],
                    "year_match": m["year_match"],
                    "crossref_score": round(m["score"], 1),
                    "cr_doi": m["doi"],
                    "cr_author": m["author"],
                    "cr_year": m["year"],
                    "cr_title": m["title"],
                    "doi_already_on": have.get(m["doi"].lower(), ""),
                }
            )
            if row["doi_already_on"]:  # another item already has this DOI: likely a duplicate
                row["confidence"] = "duplicate?"
        else:
            row.update({"confidence": "not found", "similarity": 0})
        rows.append(row)
        if n % 50 == 0:
            print(f"  ...{n}/{len(missing)}")

    high = [r for r in rows if r["confidence"] == "high"]
    low = [r for r in rows if r["confidence"] == "low"]
    print(f"\n  High confidence:  {len(high)}")
    print(f"  Low confidence:   {len(low)}")
    print(
        f"  DOI already used by another item (possible duplicates): "
        f"{sum(r['confidence'] == 'duplicate?' for r in rows)}"
    )
    print(f"  Poor / not found: {sum(r['confidence'] in ('poor', 'not found') for r in rows)}")

    order = {"high": 0, "low": 1, "duplicate?": 2, "poor": 3, "not found": 4}
    rows.sort(key=lambda r: (order[r["confidence"]], -r["similarity"]))
    path = write_csv(output_path(args.out_dir, "found_dois", ".csv"), rows, FIELDS)
    print(f"  Results saved to {path}")

    if not high and not low:
        return 0
    rule(f"HIGH-CONFIDENCE MATCHES — first 20 of {len(high)}")
    for r in high[:20]:
        print(f"  {r['first_author'] or '?':20s} {r['year']}  similarity {r['similarity']}")
        print(f"    Zotero:   {r['title'][:90]}")
        print(f"    CrossRef: {r['cr_title'][:90]}  [{r['cr_doi']}]")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0

    rule("APPLY")
    print(f"  1. High-confidence matches only ({len(high)})")
    print(f"  2. High and low confidence ({len(high) + len(low)}) — review the CSV first")
    print("  3. Cancel")
    choice = args.which or choose("\nEnter 1, 2 or 3: ", ["1", "2", "3"])
    to_apply = {"1": high, "2": high + low}.get(choice)
    if not to_apply:
        print("Nothing changed.")
        return 0
    if not confirm("add dois", args.yes):
        return 1

    updates = [{"key": r["key"], "version": r["version"], "DOI": r["cr_doi"]} for r in to_apply]
    res = zot.write_items(updates)
    retry = [updates[int(i)]["key"] for i, e in res.failed.items() if e.get("code") == 412]
    redone = 0
    if retry:  # changed since we read it: re-read, and write only if the DOI is still empty
        fresh = {i["key"]: i for i in zot.items_by_key(retry)}
        doi_for = {u["key"]: u["DOI"] for u in updates}
        again = [
            {"key": k, "version": fresh[k]["version"], "DOI": doi_for[k]}
            for k in retry
            if k in fresh and not item_doi(fresh[k]["data"])
        ]
        if again:
            redone = len(zot.write_items(again).successful)
    failed = len(res.failed) - redone
    print(f"\nUpdated: {len(res.successful) + redone}  Failed or skipped: {failed}")
    return 1 if failed else 0
