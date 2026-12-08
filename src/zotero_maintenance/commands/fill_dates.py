"""Fill empty publication dates from CrossRef, by DOI, or by a confident title search.

Only items whose ``date`` field is empty are touched. The date is written as ``YYYY``,
``YYYY-MM`` or ``YYYY-MM-DD``, whichever CrossRef supplies.
"""

from __future__ import annotations

from ..client import Zotero
from ..crossref import CrossRef
from ..util import (
    confirm,
    first_author,
    item_doi,
    normalise_title,
    output_path,
    rule,
    title_similarity,
    write_csv,
)

FIELDS = ["status", "key", "first_author", "title", "doi", "source", "date"]
SKIP = {"attachment", "note", "annotation"}


def crossref_date(work: dict) -> str:
    """Earliest date CrossRef gives for the work, as Zotero-friendly text."""
    best: list[int] = []
    for field in ("published", "issued", "published-print", "published-online"):
        parts = ((work.get(field) or {}).get("date-parts") or [[]])[0]
        parts = [p for p in parts if p]
        if parts and (not best or parts < best):
            best = parts
    if not best or not 1000 <= best[0] <= 2100:
        return ""
    return "-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(best[:3]))


def by_title(cr: CrossRef, data: dict) -> tuple[str, str]:
    """Return (date, doi) from a title search, only when the title and first author agree."""
    title, author = data.get("title", ""), first_author(data)
    for w in cr.search(title, author, rows=3):
        t = (w.get("title") or [""])[0]
        if title_similarity(title, t) < 0.95 or w.get("type") in ("peer-review", "component"):
            continue
        fam = ((w.get("author") or [{}])[0]).get("family", "")
        if author and normalise_title(fam) != normalise_title(author):
            continue
        if d := crossref_date(w):
            return d, w.get("DOI", "")
    return "", ""


def run(zot: Zotero, args) -> int:
    print("Fetching items...")
    items = [
        i for i in zot.items(top=True) if i["data"]["itemType"] not in SKIP and "date" in i["data"]
    ]
    missing = [i for i in items if not (i["data"].get("date") or "").strip()]
    with_doi = [i for i in missing if item_doi(i["data"])]
    print(f"  {len(items)} items; {len(missing)} have no date; {len(with_doi)} of those have a DOI")
    if args.limit:
        missing = missing[: args.limit]
        print(f"  (checking the first {len(missing)} only: --limit)")

    cr = CrossRef(email=args.email)
    rows = []
    for n, i in enumerate(missing, 1):
        d = i["data"]
        doi, date, source = item_doi(d), "", ""
        if doi:
            date, source = crossref_date(cr.work(doi) or {}), "CrossRef (DOI)"
        if not date and d.get("title") and not args.doi_only:
            date, found = by_title(cr, d)
            source = f"CrossRef (title) {found}" if date else ""
        rows.append(
            {
                "status": "fill" if date else "not found",
                "key": i["key"],
                "version": i["version"],
                "first_author": first_author(d),
                "title": d.get("title", "")[:90],
                "doi": doi,
                "source": source,
                "date": date,
            }
        )
        if n % 50 == 0:
            print(f"  ...{n}/{len(missing)}")

    fill = [r for r in rows if r["status"] == "fill"]
    print(f"\n  Dates found: {len(fill)} of {len(rows)}")
    path = write_csv(output_path(args.out_dir, "dates", ".csv"), rows, FIELDS)
    print(f"  Report saved to {path}")
    if not fill:
        return 0
    rule(f"PREVIEW — first 10 of {len(fill)}")
    for r in fill[:10]:
        print(
            f"  {r['date']:10s} {r['first_author'] or '?':15s} {r['title'][:60]}  [{r['source'][:30]}]"
        )
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0
    if not confirm("fill dates", args.yes):
        return 1
    updates = [{"key": r["key"], "version": r["version"], "date": r["date"]} for r in fill]
    res = zot.write_items(updates)
    print(f"\nUpdated: {len(res.successful)}  Failed: {len(res.failed)}")
    return 1 if res.failed else 0
