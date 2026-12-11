"""Wikidata adapter against recorded, synthetic responses (no network)."""

import json

import httpx
import pytest

from interlock.model import Ref
from interlock.sources import Http, SourceError, Wikidata
from interlock.store import Store


def item_link(target):
    return {"mainsnak": {"datavalue": {"type": "wikibase-entityid", "value": {"id": target}}}}


def statement(sid, target, rank="normal", start=None, refs=False):
    st = item_link(target) | {"id": sid, "rank": rank}
    if start:
        st["qualifiers"] = {"P580": [{"datavalue": {"value": {"time": f"+{start}T00:00:00Z",
                                                               "precision": 11}}}]}
    if refs:
        st["references"] = [{"snaks": {}}]
    return st


def entity(qid, label, human=False, claims=None):
    c = dict(claims or {})
    c["P31"] = [item_link("Q5" if human else "Q43229")]
    return {"id": qid, "labels": {"en": {"value": label}}, "claims": c}


# A synthetic world. Every name is made up.
ENTITIES = {
    "Q9000001": entity("Q9000001", "Person A", human=True, claims={
        "P108": [statement("Q9000001$def", "Q9000102")],
        "P463": [statement("Q9000001$old", "Q9000103", rank="deprecated")],
    }),
    "Q9000009": entity("Q9000009", "Person A", human=True),
    "Q9000300": entity("Q9000300", "Person A Ltd"),
    "Q9000101": entity("Q9000101", "Example Gallery Trust", claims={
        "P3320": [statement("Q9000101$abc", "Q9000001", start="2019-01-01", refs=True)],
    }),
    "Q9000102": entity("Q9000102", "Example Holdings Ltd"),
    "Q9000103": entity("Q9000103", "Sample Arts Foundation"),
    "Q9000500": entity("Q9000500", "Example Painting", claims={
        "P127": [statement("Q9000500$art", "Q9000101")],
        "P170": [statement("Q9000500$cre", "Q9000009")],
    }),
    "Q9000104": entity("Q9000104", "Example Media Group", claims={
        "P127": [statement("Q9000104$ghi", "Q9000102")],
    }),
}
SEARCH = {"search": [
    {"id": "Q9000009", "label": "Person A", "description": "synthetic footballer"},
    {"id": "Q9000001", "label": "Person A", "description": "synthetic museum trustee"},
    {"id": "Q9000300", "label": "Person A Ltd", "description": "synthetic company"},
]}
E = "http://www.wikidata.org/entity/"
INCOMING = {
    "ps:P127 wd:Q9000101 ": {"results": {"bindings": [
        {"other": {"value": E + "Q9000500"}, "stmt": {"value": E + "statement/Q9000500-art"}},
    ]}},
    "ps:P3320 wd:Q9000001 ": {"results": {"bindings": [
        {"other": {"value": E + "Q9000101"}, "stmt": {"value": E + "statement/Q9000101-abc"}},
    ]}},
}


def world(req: httpx.Request) -> httpx.Response:
    params = req.url.params
    if "sparql" in req.url.path:
        q = params["query"]
        for pattern, resp in INCOMING.items():
            if pattern in q:
                return httpx.Response(200, json=resp)
        return httpx.Response(200, json={"results": {"bindings": []}})
    if params.get("action") == "wbsearchentities":
        return httpx.Response(200, json=SEARCH)
    ids = params["ids"].split("|")
    return httpx.Response(200, json={"entities": {
        i: ENTITIES.get(i, {"id": i, "missing": ""}) for i in ids}})


def make(handler=world, store=None):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Wikidata(Http(store, client=client, sleep=lambda s: None))


def test_search_ranks_by_type_and_hint():
    cands = make().search("Person A", type="person", hint="museum trustee")
    assert cands[0].ref.value == "Q9000001"  # hint words lift it above the footballer
    assert cands[0].score == 1.0
    assert cands[-1].ref.value == "Q9000300"  # wrong type sinks
    assert cands[-1].ref.type == "org"


def test_links_outgoing_and_incoming_oriented_person_to_org():
    claims = make().links(Ref("wikidata", "Q9000001", "Person A", "person"))
    by_pred = {c.predicate: c for c in claims}
    assert set(by_pred) == {"employed_by", "board_member_of"}  # deprecated one dropped

    board = by_pred["board_member_of"]
    assert (board.subject.value, board.object.value) == ("Q9000001", "Q9000101")
    assert board.object.label == "Example Gallery Trust" and board.object.type == "org"
    assert board.start == "2019-01-01" and board.confidence == "high"
    assert board.record_id == "Q9000101$abc" and board.licence == "CC0-1.0"
    assert board.url == "https://www.wikidata.org/wiki/Q9000101#Q9000101$abc"

    job = by_pred["employed_by"]
    assert (job.subject.value, job.object.value) == ("Q9000001", "Q9000102")
    assert job.confidence == "medium"


def test_owned_by_is_reversed():
    (c,) = make().links(Ref("wikidata", "Q9000104", "Example Media Group", "org"))
    assert (c.subject.value, c.predicate, c.object.value) == ("Q9000102", "owns", "Q9000104")
    assert c.subject.label == "Example Holdings Ltd"


def test_artworks_owned_by_a_museum_are_skipped():
    wd = make()
    claims = wd.links(Ref("wikidata", "Q9000101", "Example Gallery Trust", "org"))
    assert [c.predicate for c in claims] == ["board_member_of"]
    assert wd.warnings == ["skipped 1 links to artworks or objects"]


def test_responses_are_cached_and_429_retried(tmp_path):
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return world(req)

    store = Store(tmp_path / "p" / "interlock.db")
    wd = make(handler, store)
    ref = Ref("wikidata", "Q9000001", "Person A", "person")
    first = len(wd.links(ref))
    n = len(calls)
    assert len(wd.links(ref)) == first == 2
    assert len(calls) == n  # second run served from cache
    assert json.loads(store.db.execute("SELECT value FROM cache LIMIT 1").fetchone()[0])


def test_incoming_failure_is_a_warning_not_a_crash():
    def handler(req):
        if "sparql" in req.url.path and "P3320" in req.url.params["query"]:
            return httpx.Response(500)
        return world(req)

    wd = make(handler)
    claims = wd.links(Ref("wikidata", "Q9000001", "Person A", "person"))
    assert [c.predicate for c in claims] == ["employed_by"]
    assert len(wd.warnings) == 1 and "P3320" in wd.warnings[0]


def test_server_error_raises_source_error():
    wd = make(lambda req: httpx.Response(500))
    with pytest.raises(SourceError):
        wd.search("x")


def test_user_agent_identifies_the_tool_only():
    seen = {}

    def handler(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, json={"search": []})

    make(handler).search("x")
    assert seen["ua"].startswith("interlock/")
