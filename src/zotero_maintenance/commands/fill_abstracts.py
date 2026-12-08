"""Fill empty abstracts from OpenAlex (batched by DOI), falling back to CrossRef.

OpenAlex ships abstracts as an inverted index (word -> positions), so the text is rebuilt in
order; paragraph breaks and markup are not preserved. CrossRef abstracts are JATS XML and are
stripped to plain text. Only items whose abstract is empty are touched.
"""

from __future__ import annotations

import re

import requests

from ..client import Zotero, chunks
from ..crossref import CrossRef
from ..util import confirm, first_author, item_doi, output_path, rule, write_csv, year

OPENALEX = "https://api.openalex.org/works"
FIELDS = ["status", "key", "first_author", "year", "title", "doi", "source", "abstract"]
SKIP_TYPES = {"attachment", "note", "annotation"}


def rebuild(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    words: dict[int, str] = {}
    for word, positions in inverted.items():
        for p in positions:
            words[p] = word
    return " ".join(words[i] for i in sorted(words))


def tidy(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)  # JATS / HTML tags
    text = re.sub(r"^\s*abstract[:.\s]+", "", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


STOP = {"with", "from", "that", "this", "their", "have", "does", "what", "when", "which", "into",
        "between", "among", "using", "based", "study", "analysis", "effects", "effect", "across"}  # fmt: skip


def stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def plausible(title: str, abstract: str) -> bool:
    """Guard against wrong abstracts attached to a DOI at the source: the abstract must share
    at least one content word (matched on its first five letters) with the title."""
    t = stems(title)
    return not t or bool(t & stems(abstract))


def openalex_abstracts(dois: list[str], email: str | None) -> dict[str, str]:
    """Abstracts by DOI, 50 per request. A DOI containing a character the filter syntax treats
    as a separator makes a whole batch fail with a 400, so such a batch is redone one by one."""
    out: dict[str, str] = {}
    http = requests.Session()

    def fetch(batch: list[str]) -> requests.Response:
        params = {
            "filter": "doi:" + "|".join(batch),
            "select": "doi,abstract_inverted_index",
            "per-page": 50,
        }
        if email:
            params["mailto"] = email
        return http.get(OPENALEX, params=params, timeout=30)

    for batch in chunks(dois, 50):
        r = fetch(batch)
        if r.status_code == 400:
            results = []
            for d in batch:
                one = fetch([d])
                if one.ok:
                    results.extend(one.json().get("results", []))
        else:
            r.raise_for_status()
            results = r.json().get("results", [])
        for w in results:
            doi = (w.get("doi") or "").removeprefix("https://doi.org/").lower()
            if text := tidy(rebuild(w.get("abstract_inverted_index"))):
                out[doi] = text
    return out


def run(zot: Zotero, args) -> int:
    print("Fetching items...")
    items = [
        i
        for i in zot.items(top=True)
        if i["data"]["itemType"] not in SKIP_TYPES and "abstractNote" in zot_fields(i)
    ]
    todo = [i for i in items if not (i["data"].get("abstractNote") or "").strip()]
    with_doi = [i for i in todo if item_doi(i["data"])]
    print(
        f"  {len(items)} items; {len(todo)} lack an abstract; {len(with_doi)} of those have a DOI"
    )
    if args.limit:
        with_doi = with_doi[: args.limit]
        print(f"  (checking the first {len(with_doi)} only: --limit)")
    if not with_doi:
        return 0

    dois = sorted({item_doi(i["data"]) for i in with_doi})
    print(f"\nQuerying OpenAlex for {len(dois)} DOIs...")
    found = {d: ("OpenAlex", t) for d, t in openalex_abstracts(dois, args.email).items()}
    print(f"  OpenAlex: {len(found)}")

    if not args.no_crossref:
        rest = [d for d in dois if d not in found]
        print(f"Trying CrossRef for the remaining {len(rest)}...")
        cr = CrossRef(email=args.email)
        for n, d in enumerate(rest, 1):
            w = cr.work(d) or {}
            if text := tidy(w.get("abstract") or ""):
                found[d] = ("CrossRef", text)
            if n % 100 == 0:
                print(f"  ...{n}/{len(rest)}")

    rows = []
    for i in with_doi:
        d = item_doi(i["data"])
        if d in found:
            src, text = found[d]
            rows.append(
                {
                    "key": i["key"],
                    "version": i["version"],
                    "first_author": first_author(i["data"]),
                    "year": year(i["data"]),
                    "title": i["data"].get("title", ""),
                    "doi": d,
                    "source": src,
                    "abstract": text,
                    "status": "ok" if plausible(i["data"].get("title", ""), text) else "check",
                }
            )
    held = [r for r in rows if r["status"] == "check"]
    rows = [r for r in rows if r["status"] == "ok"] + held
    print(f"\n  Abstracts found: {len(rows)} of {len(with_doi)}")
    print(f"  Held back (abstract shares no word with the title; see CSV): {len(held)}")
    path = write_csv(output_path(args.out_dir, "abstracts", ".csv"), rows, FIELDS)
    print(f"  Saved to {path}")
    rows = [r for r in rows if r["status"] == "ok"]
    if not rows:
        return 0

    rule(f"PREVIEW — first 5 of {len(rows)}")
    for r in rows[:5]:
        print(f"  {r['first_author'] or '?'} {r['year']} [{r['source']}]  {r['title'][:70]}")
        print(f"    {r['abstract'][:200]}...")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0
    if not confirm("fill abstracts", args.yes):
        return 1

    updates = [
        {"key": r["key"], "version": r["version"], "abstractNote": r["abstract"]} for r in rows
    ]
    res = zot.write_items(updates)
    print(f"\nUpdated: {len(res.successful)}  Failed: {len(res.failed)}")
    for i, e in list(res.failed.items())[:20]:
        print(f"  ✗ {updates[int(i)]['key']}: {e.get('message')}")
    return 1 if res.failed else 0


def zot_fields(item: dict) -> set[str]:
    """Item types without an abstract field (e.g. webpage-less types) are skipped."""
    return set(item["data"])
