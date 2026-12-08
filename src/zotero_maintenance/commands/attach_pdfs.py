"""Match a folder of PDFs to existing library items, then write a script that attaches them.

Each PDF is identified from its content, not its file name: a DOI in the first pages, an ISBN
(in the text or the file name), the PDF's own title, or a library title found in the first page.
Nothing is written to Zotero by this command. It produces a short JavaScript snippet, copied to
the clipboard on macOS, for Zotero's Tools > Developer > Run JavaScript window. Zotero then
attaches each file itself, so the file reaches wherever file sync is set up (WebDAV or
zotero.org) without the web API's upload, which would bypass WebDAV.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from ..client import Zotero
from ..util import (
    DOI_RE,
    first_author,
    item_doi,
    normalise_doi,
    normalise_title,
    output_path,
    rule,
    title_similarity,
    write_csv,
    year,
)

FIELDS = ["status", "file", "matched_by", "zotero_key", "first_author", "year", "title"]
SKIP = {"attachment", "note", "annotation"}


def pdf_text(path: Path, pages: int = 2) -> str:
    r = subprocess.run(
        ["pdftotext", "-l", str(pages), str(path), "-"], capture_output=True, text=True
    )
    return r.stdout if r.returncode == 0 else ""


def pdf_title(path: Path) -> str:
    r = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
    m = re.search(r"^Title:\s*(.+)$", r.stdout, re.MULTILINE)
    return m.group(1).strip() if m else ""


def isbns(text: str) -> set[str]:
    out = set()
    for m in re.finditer(r"(?<![\dX])((?:\d[\s-]?){9}[\dXx]|(?:\d[\s-]?){12}\d)(?![\dX])", text):
        digits = re.sub(r"[\s-]", "", m.group(1)).upper()
        if len(digits) in (10, 13):
            out.add(digits)
    return out


def snippet(pairs: list[tuple[str, Path]]) -> str:
    rows = ",\n  ".join(f"[{json.dumps(k)}, {json.dumps(str(p))}]" for k, p in pairs)
    return f"""// Attach {len(pairs)} PDF(s) to existing items. Tools > Developer > Run JavaScript.
const jobs = [
  {rows}
];
const libraryID = Zotero.Libraries.userLibraryID;
let ok = 0, failed = [];
for (const [key, path] of jobs) {{
  try {{
    const parent = Zotero.Items.getByLibraryAndKey(libraryID, key);
    if (!parent) throw new Error("no item " + key);
    await Zotero.Attachments.importFromFile({{ file: path, libraryID, parentItemID: parent.id }});
    ok++;
  }} catch (e) {{
    failed.push(key + ": " + e.message);
  }}
}}
return ok + " attached" + (failed.length ? "; FAILED: " + failed.join(" | ") : "");
"""


def run(zot: Zotero, args) -> int:
    if not shutil.which("pdftotext"):
        print("Needs poppler (pdftotext, pdfinfo): brew install poppler")
        return 2
    files = sorted(args.folder.glob("*.pdf"))
    print(f"{len(files)} PDFs in {args.folder}")
    if not files:
        return 0

    print("Fetching library...")
    items = [i for i in zot.items(top=True) if i["data"]["itemType"] not in SKIP]
    has_pdf = {
        a["data"]["parentItem"]
        for a in zot.items(itemType="attachment")
        if a["data"].get("contentType") == "application/pdf" and a["data"].get("parentItem")
    }
    by_doi: dict[str, list[dict]] = {}
    by_isbn: dict[str, list[dict]] = {}
    for i in items:
        if d := item_doi(i["data"]):
            by_doi.setdefault(d, []).append(i)
        for raw in re.split(r"[\s,;]+", i["data"].get("ISBN", "") or ""):
            if d := re.sub(r"[^\dXx]", "", raw).upper():
                by_isbn.setdefault(d, []).append(i)

    rows, pairs = [], []
    for f in files:
        text = pdf_text(f)
        meta = pdf_title(f)
        cands: list[tuple[str, list[dict]]] = []
        dois = {normalise_doi(m.group(1).rstrip(".,;)")) for m in DOI_RE.finditer(text)}
        for d in dois:
            if d in by_doi:
                cands.append(("DOI", by_doi[d]))
        for n in isbns(f.stem + " " + text):
            if n in by_isbn:
                cands.append(("ISBN", by_isbn[n]))
        if not cands and meta:
            hits = [i for i in items if title_similarity(meta, i["data"].get("title", "")) >= 0.95]
            if hits:
                cands.append(("PDF title", hits))
        if not cands:
            ntext = normalise_title(text[:4000])
            hits = [
                i
                for i in items
                if len(normalise_title(i["data"].get("title"))) >= 25
                and normalise_title(i["data"].get("title")) in ntext
            ]
            if hits:
                longest = max(len(normalise_title(i["data"]["title"])) for i in hits)
                cands.append(
                    (
                        "title in text",
                        [i for i in hits if len(normalise_title(i["data"]["title"])) == longest],
                    )
                )
        row = {"file": f.name, "status": "no match", "matched_by": ""}
        found = {i["key"]: i for _, group in cands for i in group}
        if len(found) == 1:
            item = next(iter(found.values()))
            row.update(
                {
                    "matched_by": cands[0][0],
                    "zotero_key": item["key"],
                    "first_author": first_author(item["data"]),
                    "year": year(item["data"]),
                    "title": item["data"].get("title", ""),
                }
            )
            if item["key"] in has_pdf and not args.force:
                row["status"] = "already has a PDF"
            else:
                row["status"] = "attach"
                pairs.append((item["key"], f.resolve()))
        elif len(found) > 1:
            row["status"] = f"ambiguous ({len(found)} items)"
        rows.append(row)

    seen: dict[str, str] = {}
    for r in rows:  # two files for one item: attach the first, flag the rest
        if r["status"] == "attach":
            if r["zotero_key"] in seen:
                r["status"] = f"same item as {seen[r['zotero_key']]}"
                pairs = [p for p in pairs if p[1].name != r["file"]]
            else:
                seen[r["zotero_key"]] = r["file"]

    rule("MATCHES")
    for r in rows:
        who = f"{r['first_author']} {r['year']}" if r.get("first_author") else ""
        print(
            f"  {r['status']:20s} {r['matched_by']:13s} {r['file'][:44]:44s} {who} {r.get('title', '')[:40]}"
        )
    write_csv(path := output_path(args.out_dir, "attach_pdfs", ".csv"), rows, FIELDS)
    print(f"\nReport saved to {path}")
    if not pairs:
        return 0

    if args.apply and not args.dry_run:
        from ..local import LocalError, LocalZotero
        from ..util import confirm

        print(f"\nAbout to attach {len(pairs)} PDFs through the Zotero desktop app.")
        if not confirm("attach pdfs", args.yes):
            return 1
        try:
            local = LocalZotero()
        except LocalError as e:
            print(e)
            return 2
        done = failed = 0
        for key, path in pairs:
            try:
                att = local.attach_pdf(key, path)
                print(f"  + {path.name} -> {key} (attachment {att})")
                done += 1
            except LocalError as e:
                print(f"  ✗ {path.name}: {e}")
                failed += 1
        print(f"\nAttached: {done}  Failed: {failed}")
        print("Zotero syncs the new files on its own schedule (WebDAV, if that is set up).")
        return 1 if failed else 0

    js = snippet(pairs)
    js_path = output_path(args.out_dir, "attach_pdfs", ".js")
    js_path.write_text(js, encoding="utf-8")
    if shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=js, text=True)
        print(f"\nSnippet for {len(pairs)} PDFs copied to the clipboard (also saved to {js_path}).")
    else:
        print(f"\nSnippet for {len(pairs)} PDFs saved to {js_path}.")
    print("In Zotero: Tools > Developer > Run JavaScript, paste, and click Run.")
    print("Or run again with --apply to attach them through the desktop app directly.")
    return 0
