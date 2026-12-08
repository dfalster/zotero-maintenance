"""Stand-ins for Zotero and its HTTP session, shared by the offline tests."""

from __future__ import annotations

import requests

from zotero_maintenance.client import WriteResult


def item(key: str, title: str = "", doi: str = "", date: str = "2018", **extra) -> dict:
    """A top-level item in the shape the API returns."""
    data = {
        "itemType": "journalArticle",
        "title": title,
        "DOI": doi,
        "date": date,
        "collections": [],
        "creators": [{"lastName": "Falster"}],
        **extra,
    }
    return {"key": key, "version": 1, "data": data}


class FakeZotero:
    """Just the pieces the commands under test call."""

    username = "tester"
    user_id = 1

    def __init__(self, items: list[dict], collections: list[dict] | None = None):
        self._items = items
        self._collections = collections or []
        self.write_results: list[WriteResult] = []
        self.written: list[list[dict]] = []
        self.by_key: dict[str, dict] = {i["key"]: i for i in items}

    def collections(self) -> list[dict]:
        return self._collections

    def items(self, *, top: bool = False, **params) -> list[dict]:
        return self._items

    def items_by_key(self, keys) -> list[dict]:
        return [self.by_key[k] for k in keys if k in self.by_key]

    def write_items(self, objects: list[dict], progress: bool = True) -> WriteResult:
        self.written.append(objects)
        return self.write_results.pop(0)


class FakeResponse:
    def __init__(self, status_code: int, headers: dict | None = None, payload=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload

    def json(self):
        return self._payload if self._payload is not None else {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeHTTP:
    def __init__(self, responses: list[FakeResponse]):
        self.responses = list(responses)
        self.calls: list[str] = []

    def request(self, method: str, url: str, **kw) -> FakeResponse:
        self.calls.append(method)
        return self.responses.pop(0)
