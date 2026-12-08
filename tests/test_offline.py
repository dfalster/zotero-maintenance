"""Unit tests that need no network or credentials."""

from pathlib import Path

import pytest

from zotero_maintenance import cli
from zotero_maintenance.commands import audit, clean_storage, find_dois
from zotero_maintenance.config import ConfigError, load_config
from zotero_maintenance.crossref import clean, summarise
from zotero_maintenance.refs import read_refs
from zotero_maintenance.util import is_blank, item_doi, normalise_doi, title_similarity, year

EXAMPLES = Path(__file__).parent.parent / "examples" / "within-group-centering"


def test_doi_normalisation():
    assert normalise_doi("https://doi.org/10.1111/ABC.1.") == "10.1111/abc.1"
    assert normalise_doi("doi: 10.5/x") == "10.5/x"
    assert item_doi({"DOI": ""}) == ""
    assert (
        item_doi({"extra": "Citation Key: x\nDOI: 10.1007/978-0-387-87458-6"})
        == "10.1007/978-0-387-87458-6"
    )


def test_year_and_blank():
    assert year({"date": "March 2013"}) == "2013"
    assert year({"date": ""}) == ""
    assert is_blank("n/a") and is_blank(None) and not is_blank("12")


def test_title_similarity_ignores_markup_and_case():
    a = "Thirty-eight years of CO<sub>2</sub> fertilization"
    b = "thirty-eight years of CO2 fertilization"
    assert title_similarity(a, b) == 1.0
    assert clean("A\n   <i>b</i>  c") == "A b c"


def test_find_dois_grading():
    item = {
        "title": "Phenotypic similarity and countergradient variation",
        "creators": [{"lastName": "Conover"}],
        "date": "1995",
    }
    work = {
        "DOI": "10.1/x",
        "title": ["Phenotypic similarity and countergradient variation"],
        "author": [{"family": "Conover"}],
        "published": {"date-parts": [[1995]]},
        "score": 50,
        "type": "journal-article",
    }
    peer_review = {**work, "type": "peer-review", "DOI": "10.1/review"}
    m = find_dois.best_match(item, [peer_review, work])
    assert m["doi"] == "10.1/x" and m["confidence"] == "high"
    assert summarise(work)["year"] == "1995"
    far = {**work, "title": ["Something else entirely about fish"]}
    assert find_dois.best_match(item, [far])["confidence"] == "poor"


def test_audit_tree_marks_only_leaf_collections_empty():
    cols = [
        {"key": "A", "data": {"name": "parent", "parentCollection": False}},
        {"key": "B", "data": {"name": "child", "parentCollection": "A"}},
    ]
    by_key, children, roots = audit.build_tree(cols)
    lines = audit.tree_lines(by_key, children, roots, {"A": 0, "B": 0})
    assert lines == ["parent  [0 items]", "  └─ child  [0 items]  *** EMPTY ***"]


def test_clean_storage_finds_cache_only_folders(tmp_path):
    s = tmp_path / "storage"
    (s / "AAAA1111").mkdir(parents=True)
    (s / "AAAA1111" / ".zotero-ft-cache").write_text("x")
    (s / "BBBB2222").mkdir()
    (s / "BBBB2222" / "paper.pdf").write_text("x")
    assert [d.name for d in clean_storage.leftover_dirs(s)] == ["AAAA1111"]


def test_examples_parse():
    refs = read_refs(EXAMPLES / "refs.csv")
    assert len(refs) == 24 and all(r["title"] for r in refs)
    from zotero_maintenance.commands.add_items import load_items

    assert len(load_items(EXAMPLES / "items.json")) == 13


def test_missing_key_is_a_clear_error(monkeypatch, tmp_path):
    monkeypatch.delenv("ZOTERO_API_KEY", raising=False)
    monkeypatch.setenv("ZOTERO_MAINTENANCE_CONFIG", str(tmp_path / "none.toml"))
    with pytest.raises(ConfigError):
        load_config()


def test_config_repr_hides_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ZOTERO_MAINTENANCE_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setenv("ZOTERO_API_KEY", "secret-value")
    assert "secret-value" not in repr(load_config())


def test_delete_tags_requires_a_target(capsys):
    from zotero_maintenance.commands import delete_tags

    args = cli.build_parser().parse_args(["delete-tags"])
    assert delete_tags.run(None, args) == 2


def test_every_command_parses():
    p = cli.build_parser()
    for name in cli.COMMANDS:
        extra = {"check-refs": ["x.csv"], "add-items": ["x.json"]}.get(name, [])
        assert p.parse_args([name, *extra]).command == name
