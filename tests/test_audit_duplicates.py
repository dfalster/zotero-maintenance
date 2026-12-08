"""Possible duplicates in the audit report."""

from __future__ import annotations

from argparse import Namespace

from fakes import FakeZotero, item
from zotero_maintenance.commands import audit


def test_duplicate_groups_split_on_doi_and_on_title_plus_year():
    items = [
        item("A1", "First paper", doi="10.1/x"),
        item("A2", "A different title", doi="https://doi.org/10.1/X"),  # same DOI, other spelling
        item("B1", "The same paper", date="2019"),
        item("B2", "the  same  paper", date="2019"),
        item("B3", "The same paper", date="2020"),  # a different year is a different work
        item("C1", ""),  # no title, no DOI: nothing to group on
    ]
    groups = audit.duplicate_groups(items)
    assert [(kind, value, [i["key"] for i in members]) for kind, value, members in groups] == [
        ("DOI", "10.1/x", ["A1", "A2"]),
        ("title", "the same paper (2019)", ["B1", "B2"]),
    ]


def test_duplicate_groups_report_an_item_once():
    # Same DOI *and* the same title: the DOI group wins, so the pair is not listed twice.
    items = [item("A1", "One title", doi="10.1/x"), item("A2", "One title", doi="10.1/x")]
    groups = audit.duplicate_groups(items)
    assert len(groups) == 1 and {i["key"] for i in groups[0][2]} == {"A1", "A2"}


def test_title_key_needs_a_title_but_not_a_year():
    assert audit._title_and_year({"title": "  ", "date": "2019"}) == ""
    assert audit._title_and_year({"title": "Shared Title", "date": ""}) == "shared title (no year)"


def test_audit_report_lists_duplicates_and_writes_a_csv(tmp_path):
    collections = [
        {"key": "COL1", "data": {"name": "papers", "parentCollection": False}, "meta": {"numItems": 4}}
    ]
    items = [
        item("A1", "First paper", doi="10.1/x"),
        item("A2", "A different title", doi="10.1/x"),
        item("B1", "The same paper", date="2019"),
        item("B2", "The same paper", date="2019"),
    ]
    assert audit.run(FakeZotero(items, collections), Namespace(out_dir=tmp_path, quiet=True)) == 0

    report = next(tmp_path.glob("audit_report_*.txt")).read_text(encoding="utf-8")
    assert "POSSIBLE DUPLICATES (2 groups, 4 items)" in report
    assert "[DOI] 10.1/x  (2 items)" in report
    assert "[title] the same paper (2019)  (2 items)" in report
    assert "Duplicate groups:           2" in report

    rows = next(tmp_path.glob("audit_duplicates_*.csv")).read_text(encoding="utf-8")
    lines = rows.strip().splitlines()
    assert lines[0] == "matched_by,value,key,first_author,year,title,doi"
    assert len(lines) == 5  # header + the four items
    assert "A2" in rows and "B2" in rows


def test_audit_without_duplicates_says_none_and_writes_no_csv(tmp_path):
    items = [item("A1", "First paper", doi="10.1/x"), item("B1", "Another paper", doi="10.2/y")]
    assert audit.run(FakeZotero(items), Namespace(out_dir=tmp_path, quiet=True)) == 0
    report = next(tmp_path.glob("audit_report_*.txt")).read_text(encoding="utf-8")
    assert "POSSIBLE DUPLICATES (0 groups, 0 items)" in report
    assert not list(tmp_path.glob("audit_duplicates_*.csv"))
