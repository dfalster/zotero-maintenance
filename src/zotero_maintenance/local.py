"""Write through the Zotero desktop app's local API (Zotero 10 and later).

Unlike the web API, a file attached here is stored by the desktop app itself, so it syncs the way
every other attachment does (WebDAV or zotero.org, whichever the app is set up to use). Writes
need a key that Zotero issues after you approve a prompt in the app; it is kept in
``~/.config/zotero-maintenance/local_api_key`` (mode 600) or in ``ZOTERO_LOCAL_KEY``.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import requests

BASE = "http://127.0.0.1:23119"
KEY_FILE = Path.home() / ".config" / "zotero-maintenance" / "local_api_key"


class LocalError(RuntimeError):
    pass


class LocalZotero:
    def __init__(self, timeout: float = 120.0):
        self.timeout = timeout
        self.api = f"{BASE}/api/users/0"
        try:
            r = requests.get(self.api + "/items", params={"limit": 1, "format": "keys"}, timeout=5)
        except requests.RequestException as e:
            raise LocalError("Zotero is not running (or its local API is off).") from e
        self.server_id = r.headers.get("Zotero-Server-ID", "")
        self.key = os.environ.get("ZOTERO_LOCAL_KEY") or self._load_key()

    def _headers(self) -> dict[str, str]:
        return {
            "Zotero-API-Key": self.key,
            "Zotero-Server-ID": self.server_id,
            "Zotero-API-Version": "3",
        }

    def _load_key(self) -> str:
        if KEY_FILE.exists():
            return KEY_FILE.read_text().strip()
        print("Asking Zotero for a local API key: approve the prompt in the Zotero window...")
        r = requests.post(
            f"{BASE}/api/local/authorize",
            json={"appName": "zotero-maintenance"},
            headers={"Zotero-Server-ID": self.server_id},
            timeout=300,
        )
        if not r.ok:
            raise LocalError(f"Zotero did not issue a key: {r.status_code} {r.text[:100]}")
        key = r.json()["key"]
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, key.encode())
        os.close(fd)
        return key

    def _version(self) -> str:
        r = requests.get(self.api + "/items", params={"limit": 1, "format": "keys"}, timeout=10)
        return r.headers["Last-Modified-Version"]

    def attach_pdf(self, parent_key: str, pdf: Path, title: str = "Full Text PDF") -> str:
        """Create a stored-file attachment under ``parent_key`` and upload ``pdf``. Returns its key."""
        data = pdf.read_bytes()
        h = self._headers()
        item = {
            "itemType": "attachment",
            "parentItem": parent_key,
            "linkMode": "imported_file",
            "title": title,
            "contentType": "application/pdf",
            "filename": pdf.name,
            "tags": [],
            "relations": {},
        }
        r = requests.post(
            self.api + "/items",
            headers={
                **h,
                "Content-Type": "application/json",
                "If-Unmodified-Since-Version": self._version(),
            },
            json=[item],
            timeout=self.timeout,
        )
        res = r.json() if r.ok else {}
        if "0" not in res.get("successful", {}):
            raise LocalError(f"could not create the attachment: {r.status_code} {r.text[:150]}")
        att = res["successful"]["0"]["key"]
        form = {
            "md5": hashlib.md5(data).hexdigest(),
            "filename": pdf.name,
            "filesize": len(data),
            "mtime": int(pdf.stat().st_mtime * 1000),
        }
        form_h = {**h, "Content-Type": "application/x-www-form-urlencoded", "If-None-Match": "*"}
        reg = requests.post(
            f"{self.api}/items/{att}/file", headers=form_h, data=form, timeout=self.timeout
        )
        if not reg.ok:
            self.delete(att)
            raise LocalError(f"upload refused: {reg.status_code} {reg.text[:150]}")
        info = reg.json()
        if info.get("exists"):
            return att
        body = info.get("prefix", "").encode() + data + info.get("suffix", "").encode()
        up = requests.post(
            info["url"],
            headers={**h, "Content-Type": info["contentType"]},
            data=body,
            timeout=self.timeout,
        )
        done = requests.post(
            f"{self.api}/items/{att}/file",
            headers=form_h,
            data={"upload": info["uploadKey"]},
            timeout=self.timeout,
        )
        if not (up.ok and done.ok):
            self.delete(att)
            raise LocalError(f"file transfer failed: {up.status_code}/{done.status_code}")
        return att

    def delete(self, key: str) -> None:
        requests.delete(
            f"{self.api}/items/{key}",
            headers={**self._headers(), "If-Unmodified-Since-Version": self._version()},
            timeout=30,
        )
