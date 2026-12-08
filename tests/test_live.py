"""Round trip through the real library. Run with ``pytest --live``.

Creates a throwaway collection and item (names start with ``zotmaint-live-test``), exercises the
write paths every command uses, and deletes both again.
"""

import uuid

import pytest

from zotero_maintenance.client import VersionConflict, Zotero
from zotero_maintenance.config import load_config
from zotero_maintenance.refs import find_in_library, resolve_collection

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def zot():
    return Zotero(load_config())


def test_round_trip(zot):
    tag = f"zotmaint-live-test-{uuid.uuid4().hex[:8]}"
    title = f"{tag} Random effects structure: keep it maximal"
    col_key = item_key = None
    try:
        col_key, _ = resolve_collection(zot, tag, create=True)
        res = zot.write_items(
            [
                {
                    "itemType": "journalArticle",
                    "title": title,
                    "date": "2013",
                    "creators": [
                        {"creatorType": "author", "lastName": "Zotmaint", "firstName": "T."}
                    ],
                    "publicationTitle": "Test",
                    "volume": "",
                    "pages": "",
                }
            ]
        )
        assert not res.failed, res.failed
        item_key = res.successful["0"]["key"]

        [item] = zot.items_by_key([item_key])
        found, how = find_in_library(zot, title)
        assert found and found["key"] == item_key, how

        # PATCH-semantics update: tags, collection, DOI and pages, leaving the title alone
        upd = {
            "key": item_key,
            "version": item["version"],
            "tags": [{"tag": tag}],
            "collections": [col_key],
            "DOI": "10.1016/j.jml.2012.11.001",
            "pages": "255–278",
        }
        res = zot.write_items([upd])
        assert not res.failed, res.failed
        [item2] = zot.items_by_key([item_key])
        d = item2["data"]
        assert d["title"] == title and d["DOI"] and d["pages"] == "255–278"
        assert col_key in d["collections"] and {"tag": tag} in d["tags"]

        # a stale version is rejected, not applied
        res = zot.write_items([{"key": item_key, "version": item["version"], "volume": "1"}])
        assert res.failed and next(iter(res.failed.values()))["code"] == 412

        assert zot.delete_tags([tag]) == 1
        [item3] = zot.items_by_key([item_key])
        assert not any(t["tag"] == tag for t in item3["data"]["tags"])
    finally:
        if item_key:
            zot.delete_items([item_key])
        if col_key:
            zot.delete_collection(col_key)
    assert zot.items_by_key([item_key]) == []


def test_stale_delete_raises(zot):
    with pytest.raises(VersionConflict):
        zot._request(
            "DELETE",
            f"{zot.base}/tags",
            params={"tag": "zotmaint-nonexistent"},
            headers={"If-Unmodified-Since-Version": "1"},
        )
