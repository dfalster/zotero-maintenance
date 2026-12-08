"""Convert ALL-CAPS titles to sentence case.

A title counts as shouting when at least 90% of its letters are upper case and it has eight or
more letters. The first word, and the first word after a colon, a question mark or a full stop,
are capitalised; known acronyms and anything containing a digit keep their capitals. Species
names cannot be recognised in capitals, so review the CSV, and use ``--only-key`` for one item.
"""

from __future__ import annotations

import re

from ..client import Zotero
from ..util import confirm, first_author, output_path, rule, write_csv, year

# kept in capitals; extend as needed
ACRONYMS = {
    "AI", "DNA", "RNA", "CO2", "UK", "USA", "US", "UN", "EU", "NSW", "ACT", "QLD", "WA", "SA", "NT",
    "VIC", "TAS", "AUS", "GIS", "LMA", "NPP", "GPP", "LAI", "FACE", "R", "NASA", "CSIRO", "UNSW",
    "PCR", "GPS", "UAV", "LIDAR", "RADAR", "MODIS", "ENSO", "IUCN", "FAO", "WHO", "CITES", "SDM",
    "SDMS", "GLM", "GLMM", "PCA", "MCMC", "TRY", "BAAD", "AVH", "ALA", "II", "III", "IV", "VI",
    "VII", "VIII", "IX", "XI", "I",
}  # fmt: skip
# always capitalised in sentence case
PROPER = {
    "australia", "australian", "australasia", "brazil", "brazilian", "africa", "african", "asia",
    "asian", "europe", "european", "america", "american", "amazon", "amazonian", "pacific",
    "atlantic", "tasmania", "tasmanian", "queensland", "victoria", "victorian", "zealand", "arctic",
    "antarctic", "mediterranean", "holocene", "pleistocene", "pliocene", "miocene", "eocene",
}  # fmt: skip
PROPER_PHRASES = [r"\b(western|eastern|northern|southern|central) (?=australia)",
                  r"\bnew (?=zealand)", r"\bsouth (?=africa|america|east asia)",
                  r"\bnorth (?=america)"]  # fmt: skip
FIELDS = ["status", "key", "first_author", "year", "old_title", "new_title"]
SKIP = {"attachment", "note", "annotation"}


def is_shouting(title: str) -> bool:
    letters = [c for c in title if c.isalpha()]
    return len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) >= 0.9


def sentence_case(title: str) -> str:
    out, start = [], True
    for tok in re.split(r"(\s+)", title.strip()):
        if not tok.strip():
            out.append(tok)
            continue
        core = re.sub(r"^\W+|\W+$", "", tok)
        if core.upper() in ACRONYMS or re.search(r"\d", core) and core.upper() == core:
            new = tok
        else:
            new = tok.lower()
            if start:
                new = re.sub(r"[a-zà-ÿ]", lambda m: m.group(0).upper(), new, count=1)
        out.append(new)
        start = bool(re.search(r"[:?!.]$|[—–]$", tok))
    return "".join(out)


def restore_names(text: str) -> str:
    """Re-capitalise proper nouns, Latin family names and taxa named after 'genus'/'section'."""
    cap = lambda w: w[:1].upper() + w[1:]  # noqa: E731
    text = re.sub(
        r"\b[a-z]+\b", lambda m: cap(m.group(0)) if m.group(0) in PROPER else m.group(0), text
    )
    text = re.sub(r"\b[a-z]+aceae\b", lambda m: cap(m.group(0)), text)
    text = re.sub(
        r"\b(genus|genera|section|subgenus|tribe) ([a-z]+)\b",
        lambda m: f"{m.group(1)} {cap(m.group(2))}", text,
    )  # fmt: skip
    for pat in PROPER_PHRASES:
        text = re.sub(pat, lambda m: cap(m.group(0)), text, flags=re.IGNORECASE)
    return text


def run(zot: Zotero, args) -> int:
    print("Fetching items...")
    items = [i for i in zot.items(top=True) if i["data"]["itemType"] not in SKIP]
    shouting = [i for i in items if is_shouting(i["data"].get("title", ""))]
    if args.only_key:
        shouting = [i for i in items if i["key"] == args.only_key]
    print(f"  {len(items)} items; {len(shouting)} with an ALL-CAPS title")
    rows = []
    for i in shouting:
        d = i["data"]
        new = restore_names(sentence_case(d.get("title", "")))
        rows.append(
            {
                "status": "fix" if new != d.get("title") else "unchanged",
                "key": i["key"],
                "version": i["version"],
                "first_author": first_author(d),
                "year": year(d),
                "old_title": d.get("title", ""),
                "new_title": new,
            }
        )
    todo = [r for r in rows if r["status"] == "fix"]
    path = write_csv(output_path(args.out_dir, "title_case", ".csv"), rows, FIELDS)
    print(f"  Report saved to {path}")
    rule(f"PREVIEW — first 15 of {len(todo)}")
    for r in todo[:15]:
        print(f"  {r['old_title'][:90]}\n  → {r['new_title'][:90]}\n")
    if not todo or args.dry_run:
        if args.dry_run:
            print("Dry run: no changes made.")
        return 0
    if not confirm("fix titles", args.yes):
        return 1
    updates = [{"key": r["key"], "version": r["version"], "title": r["new_title"]} for r in todo]
    res = zot.write_items(updates)
    print(f"Updated: {len(res.successful)}  Failed: {len(res.failed)}")
    return 1 if res.failed else 0
