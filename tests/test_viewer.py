"""Viewer: graph data, the local server and the self-contained export. Synthetic data only."""

import json
import threading

import httpx
import pytest

from fakes import EDGES, claim
from interlock.store import Store
from interlock.viewer import export_html, graph_data, make_server


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "demo" / "interlock.db")
    s.add_claims([claim(*e, n) for n, e in enumerate(EDGES)])
    s.set_claim_review(s.claims()[0]["id"], "rejected", "test")
    yield s
    s.close()


def test_graph_data(store):
    d = graph_data(store)
    assert len(d["nodes"]) == 6 and len(d["edges"]) == 4  # rejected claim left out
    holdings = next(n for n in d["nodes"] if n["name"] == "Example Holdings Ltd")
    assert holdings["degree"] == 3
    assert holdings["ids"][0]["url"] == "https://www.wikidata.org/wiki/Q9000102"
    assert d["attribution"][0]["source"] == "wikidata"
    assert "personal data" in d["personal_data_note"]
    assert d["project"] == "demo"


def test_export_is_self_contained_and_recorded(store, tmp_path):
    out = tmp_path / "graph.html"
    counts = export_html(store, out)
    html = out.read_text()
    assert counts == {"entities": 6, "claims": 4}
    assert "Cytoscape Consortium" in html  # library inlined
    assert "Research working file" in html and "don’t publish" in html
    assert "Example Holdings Ltd" in html
    assert "<script src=" not in html and "cdnjs" not in html and "googleapis" not in html
    assert "connect-src 'self'" in html  # page CSP blocks outside requests
    assert str(out.resolve()) in store.exports()


def test_export_escapes_script_breakouts(tmp_path):
    from fakes import GALLERY
    from interlock.model import FoundClaim, Ref
    s = Store(tmp_path / "x" / "interlock.db")
    evil = Ref("wikidata", "Q1", "</script><script>alert(1)</script>", "person")
    s.add_claims([FoundClaim(subject=evil, predicate="member_of", object=GALLERY, source="wikidata",
                             record_id="r", licence="CC0-1.0", url="")])
    out = tmp_path / "g.html"
    export_html(s, out)
    html = out.read_text()
    assert "</script><script>alert(1)" not in html


def test_server_needs_the_token_and_serves_local_only(store):
    server, token = make_server(store.path, port=0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        host, port = server.server_address
        assert host == "127.0.0.1"
        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/").status_code == 404
        assert httpx.get(f"{base}/graph.json").status_code == 404
        page = httpx.get(f"{base}/{token}/")
        assert page.status_code == 200 and "Content-Security-Policy" in page.headers
        assert f"/{token}/cytoscape.min.js" in page.text
        assert httpx.get(f"{base}/{token}/cytoscape.min.js").status_code == 200
        data = httpx.get(f"{base}/{token}/graph.json").json()
        assert len(data["edges"]) == 4
        assert page.headers["cache-control"] == "no-store"
    finally:
        server.shutdown()
        server.server_close()
