"""Fill missing volume, issue and pages on journal articles from CrossRef, by DOI."""

from __future__ import annotations

from ..client import Zotero
from ..crossref import CrossRef
from ..util import confirm, first_author, is_blank, item_doi, output_path, rule, write_csv, year

FIELDS = [
    "key",
    "first_author",
    "year",
    "title",
    "doi",
    "missing",
    "current_volume",
    "current_issue",
    "current_pages",
    "fill_volume",
    "fill_issue",
    "fill_pages",
    "status",
]

CROSSREF_FIELD = {"volume": "volume", "issue": "issue", "pages": "page"}


def proposed(missing: list[str], work: dict | None) -> dict[str, str]:
    if not work:
        return {}
    out = {}
    for f in missing:
        v = work.get(CROSSREF_FIELD[f])
        if v and not is_blank(v):
            out[f] = str(v)
    return out


def run(zot: Zotero, args) -> int:
    cr = CrossRef(email=args.email)

    print("Fetching journal articles...")
    articles = zot.items(itemType="journalArticle")
    incomplete = []
    for a in articles:
        miss = [f for f in ("volume", "issue", "pages") if is_blank(a["data"].get(f))]
        if miss:
            incomplete.append((a, miss))
    with_doi = [(a, m) for a, m in incomplete if item_doi(a["data"])]
    print(f"  {len(articles)} articles; {len(incomplete)} missing volume, issue or pages")
    print(f"  With a DOI (can be filled): {len(with_doi)}")
    print(f"  Without a DOI (manual):     {len(incomplete) - len(with_doi)}")
    if args.limit:
        with_doi = with_doi[: args.limit]
        print(f"  (checking the first {len(with_doi)} only: --limit)")

    rows = []
    print(f"\nQuerying CrossRef for {len(with_doi)} DOIs...")
    for n, (a, miss) in enumerate(with_doi, 1):
        d = a["data"]
        fill = proposed(miss, cr.work(item_doi(d)))
        rows.append(
            {
                "key": a["key"],
                "version": a["version"],
                "first_author": first_author(d),
                "year": year(d),
                "title": d.get("title", ""),
                "doi": item_doi(d),
                "missing": ", ".join(miss),
                "current_volume": d.get("volume", ""),
                "current_issue": d.get("issue", ""),
                "current_pages": d.get("pages", ""),
                "fill_volume": fill.get("volume", ""),
                "fill_issue": fill.get("issue", ""),
                "fill_pages": fill.get("pages", ""),
                "fill": fill,
                "status": "fillable" if fill else "crossref has nothing to add",
            }
        )
        if n % 50 == 0:
            print(f"  ...{n}/{len(with_doi)}")
    for a, miss in incomplete:
        if not item_doi(a["data"]):
            d = a["data"]
            rows.append(
                {
                    "key": a["key"],
                    "first_author": first_author(d),
                    "year": year(d),
                    "title": d.get("title", ""),
                    "missing": ", ".join(miss),
                    "status": "no DOI",
                }
            )

    fillable = [r for r in rows if r.get("fill")]
    path = write_csv(output_path(args.out_dir, "missing_metadata", ".csv"), rows, FIELDS)
    print(f"\n  Can fill: {len(fillable)}")
    print(f"  Report saved to {path}")
    if not fillable:
        return 0

    rule(f"PREVIEW — first 20 of {len(fillable)}")
    for r in fillable[:20]:
        change = "  |  ".join(f"{k}: '{r['current_' + k]}' → '{v}'" for k, v in r["fill"].items())
        print(f"  {r['first_author'] or '?':20s} {r['year']}  {change}")
        print(f"    {r['title'][:90]}")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0
    if not confirm("fill metadata", args.yes):
        return 1

    updates = [{"key": r["key"], "version": r["version"], **r["fill"]} for r in fillable]
    res = zot.write_items(updates)
    print(f"\nUpdated: {len(res.successful)}  Failed: {len(res.failed)}")
    for i, e in list(res.failed.items())[:20]:
        print(f"  ✗ {updates[int(i)]['key']}: {e.get('message')}")
    return 1 if res.failed else 0
