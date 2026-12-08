"""CrossRef REST API lookups (https://api.crossref.org)."""

from __future__ import annotations

import re
import time
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__

API = "https://api.crossref.org"


def clean(text: str | None) -> str:
    """Collapse whitespace and strip simple markup from a CrossRef title."""
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


class CrossRef:
    def __init__(self, email: str | None = None, pause: float = 0.05, timeout: float = 20.0):
        self.email = email
        self.pause = pause
        self.timeout = timeout
        self.http = requests.Session()
        ua = f"zotero-maintenance/{__version__}"
        if email:
            ua += f" (mailto:{email})"  # CrossRef's polite pool
        self.http.headers["User-Agent"] = ua
        retry = Retry(
            total=5,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            respect_retry_after_header=True,
        )
        self.http.mount("https://", HTTPAdapter(max_retries=retry))

    def _get(self, url: str, **params) -> requests.Response | None:
        if self.email:
            params["mailto"] = self.email
        try:
            r = self.http.get(url, params=params, timeout=self.timeout)
        except requests.RequestException:
            return None
        finally:
            time.sleep(self.pause)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r

    def work(self, doi: str) -> dict | None:
        r = self._get(f"{API}/works/{quote(doi.strip(), safe='')}")
        return r.json().get("message") if r else None

    def search(self, title: str, author: str = "", year: str = "", rows: int = 3) -> list[dict]:
        params = {
            "query.bibliographic": title,
            "rows": rows,
            "select": "DOI,title,author,published,score,type",
        }
        if author:
            params["query.author"] = author
        if year:
            params["filter"] = f"from-pub-date:{year},until-pub-date:{year}"
        r = self._get(f"{API}/works", **params)
        return r.json().get("message", {}).get("items", []) if r else []


def summarise(work: dict) -> dict:
    """Pull the fields we compare against out of a CrossRef work record."""
    authors = work.get("author") or []
    first = (authors[0].get("family") or authors[0].get("name", "")) if authors else ""
    parts = (work.get("published") or {}).get("date-parts") or [[]]
    year = str(parts[0][0]) if parts and parts[0] else ""
    return {
        "doi": work.get("DOI", ""),
        "score": float(work.get("score", 0)),
        "title": clean((work.get("title") or [""])[0]),
        "author": first,
        "year": year,
    }
