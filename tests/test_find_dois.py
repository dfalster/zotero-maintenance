"""`find-dois` must report a failed write in its exit status."""

from __future__ import annotations

from argparse import Namespace

from fakes import FakeZotero, item
from zotero_maintenance.client import WriteResult
from zotero_maintenance.commands import find_dois


class FakeCrossRef:
    work = {
        "DOI": "10.1/x",
        "title": ["Phenotypic similarity and countergradient variation"],
        "author": [{"family": "Conover"}],
        "published": {"date-parts": [[1995]]},
        "score": 60,
        "type": "journal-article",
    }

    def __init__(self, email=None, **_):
        self.email = email

    def search(self, *_, **__):
        return [self.work]


def args(tmp_path) -> Namespace:
    return Namespace(
        out_dir=tmp_path,
        dry_run=False,
        yes=True,
        email=None,
        limit=None,
        item_type="journalArticle",
        which="1",
    )


def zotero_item() -> dict:
    return item(
        "Z1",
        "Phenotypic similarity and countergradient variation",
        date="1995",
        creators=[{"lastName": "Conover"}],
    )


def test_exits_one_when_a_write_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(find_dois, "CrossRef", FakeCrossRef)
    zot = FakeZotero([zotero_item()])
    zot.write_results = [WriteResult(failed={"0": {"code": 500, "message": "server error"}})]
    assert find_dois.run(zot, args(tmp_path)) == 1


def test_retries_a_conflict_once_and_reports_success(tmp_path, monkeypatch):
    monkeypatch.setattr(find_dois, "CrossRef", FakeCrossRef)
    zot = FakeZotero([zotero_item()])
    zot.by_key = {"Z1": {**zotero_item(), "version": 2}}
    zot.write_results = [
        WriteResult(failed={"0": {"code": 412, "message": "precondition failed"}}),
        WriteResult(successful={"0": {"key": "Z1", "data": {"title": "x"}}}),
    ]
    assert find_dois.run(zot, args(tmp_path)) == 0
    assert len(zot.written) == 2 and zot.written[1][0]["version"] == 2


def test_returns_zero_when_nothing_is_applied(tmp_path, monkeypatch):
    monkeypatch.setattr(find_dois, "CrossRef", FakeCrossRef)
    zot = FakeZotero([zotero_item()])
    a = args(tmp_path)
    a.dry_run = True
    assert find_dois.run(zot, a) == 0
    assert not zot.written
