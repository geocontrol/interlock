"""The graph viewer: `interlock view` serves a local page; `interlock view --export` writes a
single self-contained HTML file.

The page loads nothing from the internet: Cytoscape.js (MIT, v3.30.2) is bundled here.
The server listens on 127.0.0.1 only, and every path carries a random token, so other
users and other sites on this machine can't read the project.
"""

from __future__ import annotations

import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path

from ..licences import ATTRIBUTION, PERSONAL_DATA_NOTE
from ..store import Store

CYTOSCAPE_VERSION = "3.30.2"
CSP = ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")

ID_LINKS = {
    "wikidata": "https://www.wikidata.org/wiki/{v}",
    "ch-company": "https://find-and-update.company-information.service.gov.uk/company/{v}",
    "ch-officer": "https://find-and-update.company-information.service.gov.uk/officers/{v}/appointments",
    "parl-member": "https://members.parliament.uk/member/{v}",
}


def _asset(name: str) -> str:
    return files(__package__).joinpath(name).read_text(encoding="utf-8")


def graph_data(store: Store) -> dict:
    """Everything the page needs, as plain JSON. Rejected claims are left out."""
    claims = store.claims()
    degree: dict[int, int] = {}
    for c in claims:
        for k in (c["subject_id"], c["object_id"]):
            degree[k] = degree.get(k, 0) + 1
    nodes = []
    for e in store.entities():
        ids = store.identifiers(e["id"])
        nodes.append({
            "id": e["id"], "name": e["name"], "type": e["type"], "status": e["status"],
            "added_by": e["added_by"], "degree": degree.get(e["id"], 0),
            "ids": [{"scheme": s, "value": v, "url": ID_LINKS[s].format(v=v) if s in ID_LINKS else None}
                    for s, v in ids],
        })
    edges = [{
        "id": c["id"], "s": c["subject_id"], "t": c["object_id"], "predicate": c["predicate"],
        "source": c["source"], "record_id": c["record_id"], "url": c["url"], "quote": c["quote"],
        "start": c["start"], "end": c["end"], "licence": c["licence"],
        "confidence": c["confidence"], "review": c["review"], "retrieved": c["retrieved"],
    } for c in claims]
    used = sorted({c["source"] for c in claims})
    attribution = [{"source": s, "statement": ATTRIBUTION[s][0], "link": ATTRIBUTION[s][1]}
                   for s in used if s in ATTRIBUTION]
    return {"nodes": nodes, "edges": edges, "attribution": attribution,
            "personal_data_note": PERSONAL_DATA_NOTE, "project": store.path.parent.name}


def render_page(data: dict | None, script_src: str | None) -> str:
    """The viewer page. With `data`, the graph is embedded (export); otherwise the page
    fetches it from the local server. With `script_src`, Cytoscape loads from the server;
    otherwise it's inlined."""
    page = _asset("index.html")
    if script_src:
        lib = f'<script src="{script_src}"></script>'
    else:
        lib = "<script>" + _asset("cytoscape.min.js").replace("</script", "<\\/script") + "</script>"
    embedded = "null" if data is None else json.dumps(data).replace("</", "<\\/")
    return (page.replace("<!--CYTOSCAPE-->", lib)
                .replace("/*DATA*/null", embedded))


def export_html(store: Store, path: Path) -> dict[str, int]:
    data = graph_data(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_page(data, None), encoding="utf-8")
    counts = {"entities": len(data["nodes"]), "claims": len(data["edges"])}
    store.record_export("html", str(path.resolve()), counts)
    return counts


def make_server(db_path: Path, port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    token = token or secrets.token_urlsafe(16)
    prefix = f"/{token}"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # no request logging: paths carry the token
            pass

        def _send(self, status: int, body: bytes, ctype: str):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in (prefix, prefix + "/"):
                self._send(200, render_page(None, f"{prefix}/cytoscape.min.js").encode(), "text/html; charset=utf-8")
            elif path == f"{prefix}/cytoscape.min.js":
                self._send(200, _asset("cytoscape.min.js").encode(), "text/javascript; charset=utf-8")
            elif path == f"{prefix}/graph.json":
                store = Store(db_path)
                try:
                    body = json.dumps(graph_data(store)).encode()
                finally:
                    store.close()
                self._send(200, body, "application/json")
            else:
                self._send(404, b"Not found", "text/plain")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, token


def serve(db_path: Path, port: int = 0, open_browser: bool = True, echo=print) -> None:
    server, token = make_server(db_path, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/{token}/"
    echo(f"Viewer running at {url}")
    echo("Only this machine can reach it, and only with that link. Press Ctrl+C to stop.")
    echo("It shows real people's names and roles: research working material, not for publishing.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
