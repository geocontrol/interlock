"""The local web app: protections, read views, decisions, notes and jobs. Synthetic data only."""

import threading
import time

import httpx
import pytest

from fakes import EDGES, GALLERY, HOLDINGS, PERSON_A2, claim
from interlock import paths
from interlock.app import make_server
from interlock.model import Candidate, FoundClaim, Ref
from interlock.store import Store


@pytest.fixture
def server(interlock_home):
    paths.check_name("demo")
    s = Store(paths.db_path("demo"))
    gid = s.add_entity("Example Gallery Trust", "org")  # an organisation the user added
    s.confirm(gid, GALLERY, how="test")
    s.add_claims([claim(*e, n) for n, e in enumerate(EDGES)])
    s.close()
    paths.set_current("demo")
    srv, token = make_server()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/{token}/"
    yield base, token, srv
    srv.shutdown()
    srv.server_close()


def get(base, path, **params):
    return httpx.get(base + path, params={"project": "demo", **params})


def post(base, token, path, body, headers=None):
    h = {"X-Interlock-Token": token, **(headers or {})}
    return httpx.post(base + path, json={"project": "demo", **body}, headers=h)


def test_needs_token_in_path_and_header(server):
    base, token, srv = server
    port = srv.server_address[1]
    assert httpx.get(f"http://127.0.0.1:{port}/").status_code == 404
    assert httpx.get(f"http://127.0.0.1:{port}/wrong/api/projects").status_code == 404
    page = httpx.get(base)
    assert page.status_code == 200 and "Research working material" in page.text
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert page.headers["cache-control"] == "no-store"
    # changes need the token header too
    assert httpx.post(base + "api/note", json={"project": "demo", "text": "x", "entity_id": 1}).status_code == 403


def test_refuses_other_hosts_and_origins(server):
    base, token, _ = server
    assert httpx.get(base + "api/projects", headers={"Host": "evil.example:80"}).status_code == 404
    r = post(base, token, "api/note", {"text": "x", "entity_id": 1}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 404
    r = httpx.post(base + "api/note", content=b'{"text":"x"}',
                   headers={"X-Interlock-Token": token, "Content-Type": "text/plain"})
    assert r.status_code == 415


def test_read_views(server):
    base, _, _ = server
    assert get(base, "api/projects").json()[0]["name"] == "demo"
    ov = get(base, "api/overview").json()
    assert ov["counts"]["claims"] == 5 and ov["people"] == 2
    assert [o["name"] for o in ov["mine"]] == ["Example Gallery Trust"]
    ents = get(base, "api/entities", q="example").json()
    assert {e["name"] for e in ents} >= {"Example Holdings Ltd", "Example Gallery Trust"}
    hid = next(e["id"] for e in ents if e["name"] == "Example Holdings Ltd")
    d = get(base, "api/entity", id=hid).json()
    assert len(d["claims"]) == 3 and d["ids"][0]["url"].startswith("https://www.wikidata.org/")
    assert get(base, "api/entity", id=9999).status_code == 404
    assert get(base, "api/overview", project="../etc").status_code == 400
    assert get(base, "api/overview", project="nope").status_code == 404
    graph = get(base, "graph")
    assert graph.status_code == 200 and "Example Holdings Ltd" in graph.text
    assert "frame-ancestors 'self'" in graph.headers["content-security-policy"]


def test_review_note_merge_and_history(server):
    base, token, _ = server
    ents = {e["name"]: e["id"] for e in get(base, "api/entities").json()}
    cid = get(base, "api/entity", id=ents["Person A"]).json()["claims"][0]["id"]
    assert post(base, token, "api/claim/review", {"id": cid, "state": "confirmed"}).json()["ok"]
    assert post(base, token, "api/claim/review", {"id": cid, "state": "bogus"}).status_code == 400

    nid = post(base, token, "api/note", {"entity_id": ents["Person A"], "text": "Checked the register"}).json()["id"]
    post(base, token, "api/note", {"claim_id": cid, "text": "Dates look right"})
    assert post(base, token, "api/note", {"entity_id": ents["Person A"], "text": "  "}).status_code == 400
    d = get(base, "api/entity", id=ents["Person A"]).json()
    assert d["notes"][0]["text"] == "Checked the register"
    assert next(c for c in d["claims"] if c["id"] == cid)["notes"][0]["text"] == "Dates look right"

    # merging moves notes to the kept entity
    assert post(base, token, "api/merge", {"keep": ents["Person B"], "drop": ents["Person A"]}).json()["ok"]
    assert get(base, "api/entity", id=ents["Person B"]).json()["notes"][0]["id"] == nid
    post(base, token, "api/note/delete", {"id": nid})
    assert get(base, "api/entity", id=ents["Person B"]).json()["notes"] == []

    actions = [h["action"] for h in get(base, "api/history").json()]
    assert {"review_claim", "note_added", "merge", "note_deleted"} <= set(actions)
    # the log records that a note was written, not what it says
    assert "Checked the register" not in str(get(base, "api/history").json())


def test_remove_deletes_notes(server):
    base, token, _ = server
    ents = {e["name"]: e["id"] for e in get(base, "api/entities").json()}
    post(base, token, "api/note", {"entity_id": ents["Example Media Group"], "text": "to go"})
    r = post(base, token, "api/entity/remove", {"id": ents["Example Media Group"]}).json()
    assert r["claims"] == 1
    s = Store(paths.db_path("demo"))
    assert s.db.execute("SELECT count(*) FROM notes").fetchone()[0] == 0
    s.close()


def test_dismissed_duplicates_stay_dismissed(server):
    base, token, _ = server
    s = Store(paths.db_path("demo"))
    s.add_claims([FoundClaim(subject=PERSON_A2, predicate="director_of", object=HOLDINGS, source="wikidata",
                             record_id="x", licence="CC0-1.0", url="")])
    s.close()
    pairs = get(base, "api/duplicates").json()
    assert pairs, "expected a same-name pair"
    p = pairs[0]
    post(base, token, "api/duplicates/dismiss", {"a": p["a"]["id"], "b": p["b"]["id"]})
    assert get(base, "api/duplicates").json() == []


class FakeParliament:
    name, schemes, licence = "parliament", ("parl-member", "parl-party", "parl-text"), "OPL-3.0"

    def search(self, name, type="unknown", hint=None):
        if name == "person a":
            return [Candidate(Ref("parl-member", "9001", "Person A", "person", "Commons member"), 1.0)]
        return []

    def links(self, ref):
        return []


def wait(base, jid):
    for _ in range(100):
        job = httpx.get(base + f"api/jobs/{jid}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("job didn't finish")


def test_suggest_job_and_decisions(server, monkeypatch):
    base, token, _ = server
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"parliament": FakeParliament()})
    job = post(base, token, "api/jobs", {"kind": "suggest", "params": {"source": "parliament"}}).json()
    job = wait(base, job["id"])
    assert job["state"] == "done", job
    g = job["result"]["groups"][0]
    assert g["entity"]["name"] == "Person A" and g["candidates"][0]["value"] == "9001"
    assert post(base, token, "api/suggest/decide", {"job": job["id"], "index": 0, "picks": [5]}).status_code == 400
    assert post(base, token, "api/suggest/decide", {"job": job["id"], "index": 0, "picks": [0]}).json()["ok"]
    s = Store(paths.db_path("demo"))
    assert s.entity_for_ref(Ref("parl-member", "9001", "", "person")) is not None
    s.close()
    assert httpx.get(base + f"api/jobs/{job['id']}").json()["result"]["groups"][0]["decided"] == "confirmed"


def test_unknown_job_and_one_job_per_project(server, monkeypatch):
    base, token, _ = server
    assert post(base, token, "api/jobs", {"kind": "rm -rf", "params": {}}).status_code == 400
    gate = threading.Event()

    class Slow(FakeParliament):
        def search(self, *a, **k):
            gate.wait(5)
            return []
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"parliament": Slow()})
    first = post(base, token, "api/jobs", {"kind": "suggest", "params": {"source": "parliament"}}).json()
    assert post(base, token, "api/jobs", {"kind": "suggest", "params": {}}).status_code == 409
    gate.set()
    assert wait(base, first["id"])["state"] == "done"
