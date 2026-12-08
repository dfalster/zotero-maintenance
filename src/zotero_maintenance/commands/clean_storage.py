"""Remove Zotero storage folders left holding only a full-text cache file.

After ZotMoov moves PDFs out of Zotero's ``storage/`` directory, each item's folder is left
with just ``.zotero-ft-cache``. This works on the local data directory, not the Web API.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ..util import confirm

CACHE_ONLY = {".zotero-ft-cache", ".zotero-ft-info", ".DS_Store"}


def leftover_dirs(storage: Path) -> list[Path]:
    out = []
    for d in sorted(p for p in storage.iterdir() if p.is_dir()):
        names = {p.name for p in d.rglob("*")}
        if names <= CACHE_ONLY:
            out.append(d)
    return out


def run(_zot, args) -> int:
    storage = args.data_dir.expanduser() / "storage"
    if not storage.is_dir():
        print(
            f"No storage directory at {storage}. Pass --data-dir (Zotero ▸ Settings ▸ Advanced ▸ Files and Folders)."
        )
        return 2
    dirs = leftover_dirs(storage)
    print(
        f"{len(dirs)} of {sum(1 for p in storage.iterdir() if p.is_dir())} folders in {storage} hold only cache files."
    )
    for d in dirs[:20]:
        print(f"  {d.name}")
    if len(dirs) > 20:
        print(f"  ... and {len(dirs) - 20} more")
    if not dirs or args.dry_run:
        if args.dry_run:
            print("Dry run: nothing removed.")
        return 0
    print("Close Zotero before continuing.")
    if not confirm("remove folders", args.yes):
        return 1
    for d in dirs:
        shutil.rmtree(d)
    print(f"Removed {len(dirs)} folders.")
    return 0
