"""Unit tests that need no network or credentials."""

from pathlib import Path

import pytest

from zotero_maintenance import cli
from zotero_maintenance.commands import audit, find_dois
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
        extra = {
            "check-refs": ["x.csv"],
            "add-items": ["x.json"],
            "pin-citekeys": ["x.bib"],
            "schedule": ["status"],
            "attach-pdfs": ["x"],
        }.get(name, [])
        assert p.parse_args([name, *extra]).command == name


def test_bibtex_reader_and_key_pinning(tmp_path):
    from zotero_maintenance.bibtex import read_bib
    from zotero_maintenance.commands.fill_dates import crossref_date
    from zotero_maintenance.commands.pin_citekeys import pinned, with_key

    bib = tmp_path / "x.bib"
    bib.write_text(
        "@article{Falster-2016a,\n  title = {A {BAAD} \n   database},\n  year = {2016},\n"
        '  doi = "10.1/ABC",\n  author = {Falster, Daniel and Others}\n}\n'
        "@comment{ignored}\n@book{Mundlak-1978, title={On pooling}, year=1978}\n"
    )
    a, b = read_bib(bib)
    assert (
        a["key"] == "Falster-2016a" and a["title"] == "A BAAD database" and a["doi"] == "10.1/ABC"
    )
    assert b["key"] == "Mundlak-1978" and b["year"] == "1978"

    assert pinned("foo\nCitation Key: Abc-2001\nbar") == "Abc-2001"
    assert with_key("", "K-1") == "Citation Key: K-1"
    assert with_key("note", "K-1") == "Citation Key: K-1\nnote"
    assert with_key("x\nCitation Key: Old-1\ny", "New-2") == "x\nCitation Key: New-2\ny"

    assert crossref_date({"published": {"date-parts": [[2018, 11, 2]]}}) == "2018-11-02"
    assert crossref_date({"issued": {"date-parts": [[2018]]}}) == "2018"
    assert crossref_date({"issued": {"date-parts": [[None]]}}) == ""


def test_abstract_rebuilding_and_plausibility():
    from zotero_maintenance.commands.fill_abstracts import plausible, rebuild, tidy

    inverted = {"Tree": [1], "growth": [2], "We": [0], "measured": [3]}
    assert rebuild(inverted) == "We Tree growth measured"
    assert rebuild(None) == "" and rebuild({}) == ""
    assert (
        tidy("<jats:p>Abstract:  Tree growth &amp; carbon</jats:p>") == "Tree growth &amp; carbon"
    )
    assert plausible("Tree growth in temperate forests", "We measured tree growth")
    assert not plausible("Tree growth", "Quantum chromodynamics of partons")
