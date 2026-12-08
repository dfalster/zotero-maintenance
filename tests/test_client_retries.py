"""The client must not replay a write after a server error, because a create is not idempotent."""

from __future__ import annotations

import pytest
import requests

from fakes import FakeHTTP, FakeResponse
from zotero_maintenance import client


def zotero_with(http) -> client.Zotero:
    zot = client.Zotero.__new__(client.Zotero)  # no config, no real session
    zot.timeout, zot.library_version, zot.http = 1.0, None, http
    return zot


def test_session_retries_reads_but_not_writes():
    retry = client._session({}).get_adapter("https://api.zotero.org").max_retries
    assert {"GET", "DELETE"} <= set(retry.allowed_methods)
    assert "POST" not in retry.allowed_methods


def test_post_waits_out_a_429_and_sends_it_again(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(client.time, "sleep", slept.append)
    http = FakeHTTP(
        [
            FakeResponse(429, {"Retry-After": "2"}),
            FakeResponse(200, {"Last-Modified-Version": "7"}, {"successful": {}}),
        ]
    )
    zot = zotero_with(http)
    assert zot._request("POST", "https://api.zotero.org/users/1/items").status_code == 200
    assert slept == [2.0]  # the server's Retry-After, not a guessed pause
    assert http.calls == ["POST", "POST"]
    assert zot.library_version == 7


def test_post_is_not_replayed_after_a_server_error(monkeypatch):
    monkeypatch.setattr(client.time, "sleep", lambda _: None)
    http = FakeHTTP([FakeResponse(503)])
    with pytest.raises(requests.HTTPError):
        zotero_with(http)._request("POST", "https://api.zotero.org/users/1/items")
    assert http.calls == ["POST"]  # one attempt: a second could create a duplicate item


def test_post_gives_up_after_the_retry_budget(monkeypatch):
    monkeypatch.setattr(client.time, "sleep", lambda _: None)
    http = FakeHTTP([FakeResponse(429) for _ in range(client.RETRIES + 1)])
    with pytest.raises(requests.HTTPError):
        zotero_with(http)._request("POST", "https://api.zotero.org/users/1/items")
    assert http.calls == ["POST"] * (client.RETRIES + 1)


@pytest.mark.parametrize(
    ("header", "attempt", "expected"),
    [
        ("3", 0, 3.0),
        ("900", 0, 60.0),
        ("-5", 0, 0.0),
        (None, 0, 1.0),
        (None, 3, 8.0),
        ("Wed, 21 Oct 2026 07:28:00 GMT", 2, 4.0),  # an HTTP-date is not a number of seconds
    ],
)
def test_retry_after_is_capped_and_understands_dates(header, attempt, expected):
    assert client._retry_after(header, attempt) == expected
