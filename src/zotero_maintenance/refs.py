"""Look up references in the library, and resolve collections by name or key.

The Zotero API's quick search does not index the DOI field, so candidates are found by title
words and then confirmed by DOI equality or by close title agreement.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .client import Zotero
from .util import first_author, item_doi, normalise_doi, normalise_title, title_similarity

TITLE_MATCH = 0.9


def read_refs(path: Path) -> list[dict]:
    """Read a CSV with a ``title`` column and optional ``label``, ``doi``, ``author``, ``year``."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = [
            {k.strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)
        ]
    if rows and "title" not in rows[0]:
        raise SystemExit(f"{path}: needs a 'title' column (optional: label, doi, author, year)")
    for r in rows:
        r.setdefault("label", r["title"][:50])
    return rows


def _search(zot: Zotero, q: str) -> list[dict]:
    if not q:
        return []
    return zot.get("/items/top", q=q, qmode="titleCreatorYear", limit=25).json()


def find_in_library(
    zot: Zotero, title: str, doi: str = "", author: str = ""
) -> tuple[dict | None, str]:
    """Return ``(item, how)`` for the best library match, or ``(None, "not found")``."""
    doi = normalise_doi(doi)
    words = normalise_title(title).split()
    queries = [" ".join(words[:8]), " ".join(words[:4] + ([author] if author else []))]
    seen: dict[str, dict] = {}
    for q in queries:
        for item in _search(zot, q):
            seen.setdefault(item["key"], item)
        if seen:
            break

    best, best_sim = None, 0.0
    for item in seen.values():
        d = item["data"]
        if d.get("itemType") in ("attachment", "note", "annotation"):
            continue
        if doi and item_doi(d) == doi:
            return item, "DOI"
        sim = title_similarity(title, d.get("title", ""))
        if author and normalise_title(author) == normalise_title(first_author(d)):
            sim += 0.02  # break ties in favour of the right first author
        if sim > best_sim:
            best, best_sim = item, sim
    if best is not None and best_sim >= TITLE_MATCH:
        return best, f"title ({min(best_sim, 1):.2f})"
    return None, "not found"


def resolve_collection(zot: Zotero, ident: str, create: bool = False) -> tuple[str, str]:
    """Find a collection by key or by name (``Parent/Child`` paths allowed); return (key, name)."""
    cols = zot.collections()
    by_key = {c["key"]: c for c in cols}
    if re.fullmatch(r"[A-Z0-9]{8}", ident) and ident in by_key:
        return ident, by_key[ident]["data"]["name"]

    def path(c) -> str:
        parts = [c["data"]["name"]]
        while (p := c["data"].get("parentCollection")) and p in by_key:
            c = by_key[p]
            parts.append(c["data"]["name"])
        return "/".join(reversed(parts))

    hits = [c for c in cols if ident in (c["data"]["name"], path(c))]
    if len(hits) == 1:
        return hits[0]["key"], path(hits[0])
    if len(hits) > 1:
        raise SystemExit(
            f"{len(hits)} collections are called {ident!r}; give its key or full path:\n  "
            + "\n  ".join(f"{c['key']}  {path(c)}" for c in hits)
        )
    if not create:
        raise SystemExit(f"No collection {ident!r}. Add --create to make it.")
    parent, _, name = ident.rpartition("/")
    parent_key = resolve_collection(zot, parent, create=True)[0] if parent else None
    key = zot.create_collection(name, parent_key)
    print(f"Created collection {ident!r} ({key})")
    return key, ident
