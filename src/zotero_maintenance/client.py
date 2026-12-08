"""A small Zotero Web API v3 client: pagination, retries, back-off and batched writes."""

from __future__ import annotations

import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__
from .config import Config

API = "https://api.zotero.org"
WRITE_BATCH = 50  # Zotero accepts at most 50 objects / keys per write request
PAGE = 100  # and returns at most 100 per page
PARALLEL = 4  # pages fetched at once; Zotero rate-limits heavier use with 429 + Retry-After
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "DELETE"})  # safe to replay after an error
RETRIES = 5


def _session(headers: dict[str, str]) -> requests.Session:
    s = requests.Session()
    s.headers.update(headers)
    retry = Retry(
        total=5,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        # Only methods that can be replayed: creating items is a POST, and a 500 that arrives
        # after Zotero has committed the batch would turn one retry into a second copy of every
        # item in it. Writes wait out a 429 in ``_request`` instead, since a refused request
        # changed nothing.
        allowed_methods=SAFE_METHODS,
        respect_retry_after_header=True,
    )
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=PARALLEL))
    return s


def chunks(seq: list, n: int) -> Iterator[list]:
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


class VersionConflict(RuntimeError):
    """The library or item changed since it was read (HTTP 412)."""


def _retry_after(header: str | None, attempt: int) -> float:
    """Seconds to wait before resending: Zotero's ``Retry-After`` when it is a number, else a
    doubling back-off, capped at a minute either way."""
    try:
        return max(0.0, min(float(header), 60.0)) if header else min(2.0**attempt, 60.0)
    except ValueError:  # an HTTP-date: the API does not send one, but a proxy might
        return min(2.0**attempt, 60.0)


@dataclass
class WriteResult:
    successful: dict[str, dict] = field(default_factory=dict)
    unchanged: dict[str, str] = field(default_factory=dict)
    failed: dict[str, dict] = field(default_factory=dict)

    def merge(self, other: dict, offset: int) -> None:
        for k, v in other.get("successful", {}).items():
            self.successful[str(int(k) + offset)] = v
        for k, v in other.get("unchanged", {}).items():
            self.unchanged[str(int(k) + offset)] = v
        for k, v in other.get("failed", {}).items():
            self.failed[str(int(k) + offset)] = v


class Zotero:
    def __init__(self, config: Config, timeout: float = 30.0):
        self.timeout = timeout
        self.http = _session(
            {
                "Zotero-API-Key": config.api_key,
                "Zotero-API-Version": "3",
                "User-Agent": f"zotero-maintenance/{__version__}",
            }
        )
        self._user_id = config.user_id
        self._username: str | None = None
        self.library_version: int | None = None

    # -- identity -------------------------------------------------------------------------

    def key_info(self) -> dict:
        r = self._request("GET", f"{API}/keys/current")
        info = r.json()
        info.pop("key", None)
        return info

    @property
    def user_id(self) -> int:
        if self._user_id is None:
            info = self.key_info()
            self._user_id = int(info["userID"])
            self._username = info.get("username")
        return self._user_id

    @property
    def username(self) -> str:
        if self._username is None:
            self._username = self.key_info().get("username", str(self.user_id))
        return self._username

    @property
    def base(self) -> str:
        return f"{API}/users/{self.user_id}"

    # -- low level ------------------------------------------------------------------------

    def _request(self, method: str, url: str, **kw) -> requests.Response:
        attempt = 0
        while True:
            r = self.http.request(method, url, timeout=self.timeout, **kw)
            # Reads and DELETEs are retried by urllib3. A POST is not replayable, so a 5xx is
            # reported to the caller; 429 means the request was refused before anything was
            # done, which is the one case where waiting and sending it again is safe.
            if r.status_code != 429 or method in SAFE_METHODS or attempt >= RETRIES:
                break
            time.sleep(_retry_after(r.headers.get("Retry-After"), attempt))
            attempt += 1
        # Zotero asks clients to pause via Backoff (seconds) on otherwise successful responses
        if backoff := r.headers.get("Backoff"):
            time.sleep(float(backoff))
        if r.status_code == 412:
            raise VersionConflict(f"{method} {url}: library or item changed since it was read")
        r.raise_for_status()
        if v := r.headers.get("Last-Modified-Version"):
            self.library_version = int(v)
        return r

    def get(self, path: str, **params) -> requests.Response:
        return self._request("GET", f"{self.base}{path}", params=params)

    def get_all(self, path: str, **params) -> list[dict]:
        """Fetch every page of a multi-object endpoint, a few pages at a time."""
        url = f"{self.base}{path}"
        params = {**params, "limit": PAGE, "start": 0}
        r = self._request("GET", url, params=params)
        out = list(r.json())
        total = int(r.headers.get("Total-Results", len(out)))
        starts = range(PAGE, total, PAGE)

        def page(start: int) -> list[dict]:
            return self._request("GET", url, params={**params, "start": start}).json()

        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            for batch in pool.map(page, starts):
                out.extend(batch)
        return out

    def count(self, path: str, **params) -> int:
        r = self.get(path, limit=1, format="keys", **params)
        return int(r.headers.get("Total-Results", 0))

    def current_library_version(self) -> int:
        self.get("/items/top", limit=1, format="keys")
        assert self.library_version is not None
        return self.library_version

    # -- reads ----------------------------------------------------------------------------

    def collections(self) -> list[dict]:
        return self.get_all("/collections")

    def items(self, *, top: bool = False, **params) -> list[dict]:
        return self.get_all("/items/top" if top else "/items", **params)

    def items_by_key(self, keys: Iterable[str]) -> list[dict]:
        out: list[dict] = []
        for batch in chunks(sorted(set(keys)), WRITE_BATCH):
            out.extend(self.get_all("/items", itemKey=",".join(batch)))
        return out

    def tags(self) -> list[dict]:
        return self.get_all("/tags")

    # -- writes ---------------------------------------------------------------------------

    def write_items(self, objects: list[dict], progress: bool = True) -> WriteResult:
        """Create items, or update them with PATCH semantics when ``key`` and ``version``
        are given, 50 per request."""
        result = WriteResult()
        for i, batch in enumerate(chunks(objects, WRITE_BATCH)):
            r = self._request("POST", f"{self.base}/items", json=batch)
            result.merge(r.json(), i * WRITE_BATCH)
            if progress and len(objects) > WRITE_BATCH:
                print(f"  ...{min((i + 1) * WRITE_BATCH, len(objects))}/{len(objects)}")
        return result

    def delete_items(self, keys: list[str]) -> int:
        version = self.current_library_version()
        for batch in chunks(keys, WRITE_BATCH):
            self._request(
                "DELETE",
                f"{self.base}/items",
                params={"itemKey": ",".join(batch)},
                headers={"If-Unmodified-Since-Version": str(version)},
            )
            version = self.library_version or version
        return len(keys)

    def delete_tags(self, names: list[str]) -> int:
        version = self.current_library_version()
        for batch in chunks(names, WRITE_BATCH):
            self._request(
                "DELETE",
                f"{self.base}/tags",
                params={"tag": " || ".join(batch)},
                headers={"If-Unmodified-Since-Version": str(version)},
            )
            version = self.library_version or version
        return len(names)

    def create_collection(self, name: str, parent: str | None = None) -> str:
        obj = {"name": name, "parentCollection": parent or False}
        r = self._request("POST", f"{self.base}/collections", json=[obj])
        res = r.json()
        if res.get("failed"):
            raise RuntimeError(f"Could not create collection {name!r}: {res['failed']}")
        return res["successful"]["0"]["key"]

    def delete_collection(self, key: str) -> None:
        version = self.current_library_version()
        self._request(
            "DELETE",
            f"{self.base}/collections/{key}",
            headers={"If-Unmodified-Since-Version": str(version)},
        )
