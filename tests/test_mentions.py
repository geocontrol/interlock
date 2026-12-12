"""seed, remove and mentions, against synthetic responses. Every person and organisation is made up."""

import csv
import io
import zipfile

import httpx
from typer.testing import CliRunner

from interlock import paths
from interlock.cli import app
from interlock.sources import Http, Parliament, Wikidata
from interlock.sources.parliament import name_matches
from interlock.store import Store
from test_parliament import LORDS, MP, PEER, COMMONS


def register_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        rows = [
            {"ID": "1", "Parent Interest ID": "", "MNIS ID": "9001", "Member": "Example Member", "PayerName": "Example Media Group"},
            {"ID": "2", "Parent Interest ID": "1", "MNIS ID": "9001", "Member": "Example Member", "PayerName": ""},
        ]
        s = io.StringIO()
        w = csv.DictWriter(s, fieldnames=["ID", "Parent Interest ID", "MNIS ID", "Member", "PayerName"])
        w.writeheader(); w.writerows(rows)
        z.writestr("PublishedInterest-Category_1.csv", "﻿" + s.getvalue())
        s = io.StringIO()
        w = csv.DictWriter(s, fieldnames=["ID", "Parent Interest ID", "MNIS ID", "Member", "DonorName", "DonorCompanyName"])
        w.writeheader()
        w.writerow({"ID": "3", "Parent Interest ID": "", "MNIS ID": "9001", "Member": "Example Member",
                    "DonorName": "", "DonorCompanyName": "Example Holdings Ltd"})
        z.writestr("PublishedInterest-Category_3.csv", s.getvalue())
    return buf.getvalue()


def world(req):
    path, params = req.url.path, req.url.params
    if path == "/api/v1/Registers":
        return httpx.Response(200, json={"items": [{"id": 832}]})
    if path == "/api/v1/Interests/csv":
        return httpx.Response(200, content=register_zip(), headers={"content-type": "application/zip"})
    if path == "/api/Members/9001":
        return httpx.Response(200, json=MP)
    if path == "/api/Members/9002":
        return httpx.Response(200, json=PEER)
    if path == "/api/v1/Interests":
        return httpx.Response(200, json=COMMONS if params["MemberId"] == "9001" else {"totalResults": 0, "items": []})
    if path == "/api/LordsInterests/Register":
        return httpx.Response(200, json=LORDS)
    return httpx.Response(404)


def parl(store=None):
    return Parliament(Http(store, client=httpx.Client(transport=httpx.MockTransport(world)), sleep=lambda s: None))


def test_name_matching_rules():
    assert name_matches("example media group", "example media group")
    assert name_matches("example media group", "the example media group trust")
    assert not name_matches("reform", "reform uk")  # one-word names must be the whole field
    assert name_matches("reform", "trustee reform institute", free_text=True)
    assert not name_matches("media", "multimedia", free_text=True)


def test_mentions_finds_commons_and_lords_entries():
    found, warnings = parl().mentions(["Example Media Group", "Example Gallery Trust", "Example Holdings"])
    assert warnings == []
    [paid] = found["Example Media Group"]
    assert paid.predicate == "paid_by" and paid.record_id == "commons/1" and paid.subject.value == "9001"
    [trustee] = found["Example Gallery Trust"]
    assert trustee.record_id == "lords/504" and trustee.confidence == "low" and trustee.predicate == "trustee_of"
    donation, director = sorted(found["Example Holdings"], key=lambda c: c.record_id)
    assert donation.subject.scheme == "ch-company" and donation.predicate == "donated_to"  # by company number
    assert director.record_id == "lords/501" and director.predicate == "director_of"


def test_cli_mentions_review_merges_into_the_organisation(monkeypatch, interlock_home):
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"parliament": parl(store)})
    r = CliRunner()
    r.invoke(app, ["project", "new", "tt"])
    r.invoke(app, ["add", "Example Media Group", "--type", "org"])
    out = r.invoke(app, ["mentions"])
    assert out.exit_code == 0, out.output
    assert "1 register entry, 1 MP or peer" in out.output and "Nothing has been added yet" in out.output
    s = Store(paths.db_path("tt"))
    assert s.claims() == []  # listing stores nothing
    s.close()
    out = r.invoke(app, ["mentions", "--review"], input="y\n")
    assert "Added 1 entry and merged them into #1" in out.output, out.output
    s = Store(paths.db_path("tt"))
    [c] = [c for c in s.claims() if c["predicate"] == "paid_by"]
    assert c["object_id"] == 1
    s.close()


def test_cli_mentions_rejection_is_remembered(monkeypatch, interlock_home):
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"parliament": parl(store)})
    r = CliRunner()
    r.invoke(app, ["project", "new", "tt2"])
    r.invoke(app, ["add", "Example Media Group", "--type", "org"])
    r.invoke(app, ["mentions", "--review"], input="n\n")
    out = r.invoke(app, ["mentions"])
    assert "No register entries name these organisations." in out.output


SPARQL = {"results": {"bindings": [
    {"item": {"value": "http://www.wikidata.org/entity/Q9000700"}, "itemLabel": {"value": "Example Policy Institute"},
     "ch": {"value": "09000700"}, "cc": {"value": "1900700"}},
    {"item": {"value": "http://www.wikidata.org/entity/Q9000701"}, "itemLabel": {"value": "Sample Ideas Unit"}},
]}}


def wd_world(req):
    if req.url.path == "/sparql":
        q = req.url.params["query"]
        if "VALUES" in q:
            assert "wd:Q9000701" in q
            return httpx.Response(200, json={"results": {"bindings": SPARQL["results"]["bindings"][1:]}})
        assert "P279*" in q and "P159" in q and "Q145" in q  # subclasses; country direct or via HQ
        assert "P576" in q  # dissolved left out by default
        return httpx.Response(200, json=SPARQL)
    return httpx.Response(404)


def test_seed_from_wikidata_and_remove(monkeypatch, interlock_home):
    def sources(store):
        return {"wikidata": Wikidata(Http(store, client=httpx.Client(transport=httpx.MockTransport(wd_world)),
                                          sleep=lambda s: None))}
    monkeypatch.setattr("interlock.cli.make_sources", sources)
    r = CliRunner()
    r.invoke(app, ["project", "new", "seeded"])
    out = r.invoke(app, ["seed", "wikidata", "--instance-of", "Q155271", "--country", "Q145"])
    assert out.exit_code == 0, out.output
    assert "2 found on Wikidata: 2 added" in out.output and "2 company or charity numbers" in out.output
    s = Store(paths.db_path("seeded"))
    first = s.entities()[0]
    assert first["added_by"] == "seed" and first["status"] == "confirmed"
    assert set(s.identifiers(first["id"])) == {("wikidata", "Q9000700"), ("ch-company", "09000700"),
                                                ("cc-charity", "1900700")}
    s.close()
    again = r.invoke(app, ["seed", "wikidata", "--instance-of", "Q155271", "--country", "Q145"])
    assert "0 added, 2 already in the project" in again.output
    bad = r.invoke(app, ["seed", "wikidata", "--instance-of", "Q1 } DROP"])
    assert bad.exit_code == 1 and "isn't a Wikidata item ID" in bad.output
    by_item = r.invoke(app, ["seed", "wikidata", "--item", "Q9000701"])
    assert "1 found on Wikidata: 0 added, 1 already" in by_item.output, by_item.output
    out = r.invoke(app, ["remove", "Sample Ideas Unit", "--yes"])
    assert out.exit_code == 0 and "Removed #2" in out.output
    s = Store(paths.db_path("seeded"))
    assert [e["name"] for e in s.entities()] == ["Example Policy Institute"]
    assert s.reviews()[-1]["action"] == "remove" and "Sample" not in s.reviews()[-1]["detail"]


def test_remove_takes_unlinked_found_entities_with_it(interlock_home):
    from fakes import EDGES, claim
    r = CliRunner()
    r.invoke(app, ["project", "new", "rm"])
    s = Store(paths.db_path("rm"))
    s.add_claims([claim(*EDGES[0], 0)])  # Person A board member of the gallery trust
    names = {e["name"]: e["id"] for e in s.entities()}
    s.close()
    out = r.invoke(app, ["remove", str(names["Example Gallery Trust"]), "--yes"])
    assert "1 links, 1 entities left with no links" in out.output
    s = Store(paths.db_path("rm"))
    assert s.entities() == []


def test_one_word_names_in_free_text_need_the_exact_spelling():
    global LORDS
    import test_parliament
    saved = test_parliament.LORDS
    try:
        test_mentions_lords = {"items": [{"value": {"member": {"id": 9002, "nameDisplayAs": "Lord Example"}, "interestCategories": [
            {"name": "Category 10", "interests": [
                {"id": 601, "interest": "Chair, environmental sustainability panel", "deletedWhen": None},
                {"id": 602, "interest": "Adviser, ExampleAbility (consultancy)", "deletedWhen": None}]}]}}]}
        def w(req):
            if req.url.path == "/api/LordsInterests/Register":
                return httpx.Response(200, json=test_mentions_lords)
            return world(req)
        p = Parliament(Http(None, client=httpx.Client(transport=httpx.MockTransport(w)), sleep=lambda s: None))
        found, _ = p.mentions(["ExampleAbility", "Sustainability Unit"])
        assert [c.record_id for c in found["ExampleAbility"]] == ["lords/602"]
    finally:
        test_parliament.LORDS = saved
