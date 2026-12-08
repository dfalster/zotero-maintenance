"""Helpers shared by the commands: item fields, matching, prompts and output files."""

from __future__ import annotations

import csv
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

DOI_RE = re.compile(r"\b(10\.\d{4,9}/\S+)", re.IGNORECASE)


# -- item fields ----------------------------------------------------------------------------


def first_author(data: dict) -> str:
    creators = data.get("creators") or []
    if not creators:
        return ""
    c = creators[0]
    return c.get("lastName") or c.get("name", "")


def year(data: dict) -> str:
    m = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", data.get("date") or "")
    return m.group(1) if m else ""


def normalise_doi(doi: str | None) -> str:
    if not doi:
        return ""
    doi = doi.strip()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.IGNORECASE)
    return doi.rstrip(".").lower()


def item_doi(data: dict) -> str:
    """DOI from the DOI field, or from an ``Extra`` line such as ``DOI: 10.x/y``
    (item types without a DOI field, e.g. books, keep it there)."""
    if doi := normalise_doi(data.get("DOI")):
        return doi
    for line in (data.get("extra") or "").splitlines():
        if line.lower().startswith("doi:") and (m := DOI_RE.search(line)):
            return normalise_doi(m.group(1))
    return ""


def normalise_title(title: str | None) -> str:
    t = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode()
    t = re.sub(r"<[^>]+>", "", t).lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalise_title(a), normalise_title(b)).ratio()


NA_VALUES = {"n/a", "na", "n.a.", "n.a", "-", "--", "none", "unknown", "?"}


def is_blank(value) -> bool:
    return not value or str(value).strip().lower() in NA_VALUES


# -- interaction ----------------------------------------------------------------------------


def confirm(phrase: str, assume_yes: bool = False) -> bool:
    """Require the user to type ``phrase`` (or pass --yes) before a write."""
    if assume_yes:
        return True
    try:
        answer = input(f'Type "{phrase}" to proceed, anything else to cancel: ').strip()
    except EOFError:
        answer = ""
    if answer != phrase:
        print("Cancelled. Nothing was changed.")
        return False
    return True


def choose(prompt: str, options: list[str]) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return options[-1]


def rule(title: str = "", width: int = 70) -> None:
    print("─" * width)
    if title:
        print(title)
        print("─" * width)


# -- output files ---------------------------------------------------------------------------


def output_path(out_dir: Path, stem: str, suffix: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return out_dir / f"{stem}_{stamp}{suffix}"


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path
