"""A small BibTeX reader: enough to pull keys, titles, DOIs, years and authors from a .bib file."""

from __future__ import annotations

import re
from pathlib import Path

ENTRY = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")


def _strip(value: str) -> str:
    value = value.strip().strip(",").strip()
    while len(value) >= 2 and (
        (value[0] == "{" and value[-1] == "}") or (value[0] == '"' and value[-1] == '"')
    ):
        value = value[1:-1].strip()
    return re.sub(r"\s+", " ", value.replace("{", "").replace("}", ""))


def _fields(body: str) -> dict[str, str]:
    """Split ``name = value, ...`` at the top brace level."""
    out: dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        m = re.compile(r"\s*([A-Za-z][A-Za-z0-9_-]*)\s*=\s*").match(body, i)
        if not m:
            i += 1
            continue
        name, i = m.group(1).lower(), m.end()
        depth, j, quoted = 0, i, False
        while j < n:
            c = body[j]
            if c == '"' and depth == 0:
                quoted = not quoted
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            elif c == "," and depth == 0 and not quoted:
                break
            j += 1
        out[name] = _strip(body[i:j])
        i = j + 1
    return out


def read_bib(path: Path) -> list[dict]:
    """Return ``[{"key", "type", "title", "doi", "year", "author", ...fields}]``."""
    text = path.read_text(encoding="utf-8")
    heads = list(ENTRY.finditer(text))
    entries = []
    for k, m in enumerate(heads):
        if m.group(1).lower() in ("comment", "string", "preamble"):
            continue
        end = heads[k + 1].start() if k + 1 < len(heads) else len(text)
        entries.append(
            {"key": m.group(2), "type": m.group(1).lower(), **_fields(text[m.end() : end])}
        )
    return entries
