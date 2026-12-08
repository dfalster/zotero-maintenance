"""Save a JSON export of every collection, item and tag (metadata only, not attachment files)."""

from __future__ import annotations

import json

from ..client import Zotero
from ..util import output_path


def run(zot: Zotero, args) -> int:
    data = {"collections": zot.collections(), "items": zot.items(), "tags": zot.tags()}
    data["library_version"] = zot.library_version
    path = output_path(args.out_dir, "zotero-api-export", ".json")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    n = {k: len(v) for k, v in data.items() if isinstance(v, list)}
    print(
        f"Saved {path} ({path.stat().st_size / 1e6:.1f} MB): {n}, version {data['library_version']}"
    )
    return 0
