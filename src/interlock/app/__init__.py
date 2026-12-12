"""`interlock app`: a local web app to explore a project and record your decisions.

It answers only on 127.0.0.1, under a random token in every path. Changes need the token in
a request header as well, and requests whose Host or Origin isn't this server are refused,
so another website open in the same browser can't read or change anything. Pages load
nothing from the internet.

Everything it shows is real people's names and roles from public records: research working
material, not for publishing.
"""

from __future__ import annotations

import json
import re
import secrets
import subprocess
import sys
import threading
import uuid
import webbrowser
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, urlsplit

from .. import paths
from ..graph import (possible_controlling_bodies, possible_duplicates, possible_org_duplicates,
                     shared_boards)
from ..store import Store
from ..viewer import CSP as VIEWER_CSP
from ..viewer import ID_LINKS, graph_data, render_page

APP_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; "
           "frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
MONEY = ("donated_to", "gave_gift_to", "funded_visit_of", "paid_by", "registered_interest_with")
BOARD = ("board_member_of", "chair_of", "chief_executive_of", "director_of", "trustee_of")
CONTROL = ("has_significant_control_over", "parent_of", "owns", "shareholder_of")
MAX_BODY = 1_000_000


class AppError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _asset(name: str) -> bytes:
    return files(__package__).joinpath(name).read_bytes()


def open_project(name: str | None) -> Store:
    name = name or paths.get_current()
    if not name:
        raise AppError(400, "No project chosen.")
    try:
        paths.check_name(name)
    except Exception as e:
        raise AppError(400, str(e))
    db = paths.db_path(name)
    if not db.exists():
        raise AppError(404, f"No project called {name}.")
    return Store(db)


def amount(text: str | None) -> float:
    """Largest £ figure in a claim's quote, for sorting money links."""
    vals = [float(x.replace(",", "")) for x in re.findall(r"£([0-9][0-9,]*(?:\.[0-9]+)?)", text or "")]
    return max(vals) if vals else 0.0


def _ids(store: Store, eid: int) -> list[dict]:
    return [{"scheme": s, "value": v, "url": ID_LINKS[s].format(v=v) if s in ID_LINKS else None}
            for s, v in store.identifiers(eid)]


def _claim(c, store: Store | None = None) -> dict:
    d = {k: c[k] for k in ("id", "subject_id", "object_id", "predicate", "start", "end", "source", "record_id",
                           "url", "quote", "licence", "confidence", "review", "retrieved")}
    d["subject_name"], d["object_name"] = c["subject_name"], c["object_name"]
    if store is not None:
        d["notes"] = [dict(n) for n in store.notes(claim_id=c["id"])]
    return d


# ---- read views ----------------------------------------------------------

def projects() -> list[dict]:
    home = paths.home()
    current = paths.get_current()
    out = []
    if home.exists():
        for d in sorted(home.iterdir()):
            if (d / "interlock.db").exists():
                s = Store(d / "interlock.db")
                try:
                    c = s.counts()
                finally:
                    s.close()
                out.append({"name": d.name, "current": d.name == current,
                            "entities": c["entities"], "claims": c["claims"]})
    return out


def overview(store: Store) -> dict:
    claims = store.claims()
    ents = {e["id"]: e for e in store.entities()}
    mine = {i for i, e in ents.items() if e["added_by"] in ("user", "seed")}
    degree = Counter()
    for c in claims:
        degree[c["subject_id"]] += 1
        degree[c["object_id"]] += 1

    boards = [{"id": p["id"], "name": p["name"], "orgs": orgs}
              for p, orgs in shared_boards(store, 2, people_only=True, current=True)[:40]]
    # Board members shared between the organisations you added or seeded.
    seats = defaultdict(set)
    for c in claims:
        if c["predicate"] in BOARD and c["object_id"] in mine and not c["end"] \
                and ents[c["subject_id"]]["type"] == "person":
            seats[c["subject_id"]].add(c["object_id"])
    pairs = Counter()
    for orgs in seats.values():
        o = sorted(orgs)
        for i, a in enumerate(o):
            for b in o[i + 1:]:
                pairs[(a, b)] += 1
    shared = [{"a": ents[a]["name"], "a_id": a, "b": ents[b]["name"], "b_id": b, "people": n}
              for (a, b), n in pairs.most_common(30)]

    money = sorted((c for c in claims if c["predicate"] in MONEY), key=lambda c: -amount(c["quote"]))
    control = [c for c in claims if c["predicate"] in CONTROL and (c["subject_id"] in mine or c["object_id"] in mine)]

    facts = defaultdict(list)
    for f in store.facts():
        if f["entity_id"] in mine:
            facts[f["entity_id"]].append(f)
    tags = defaultdict(list)
    for t in store.tags():
        tags[t["entity_id"]].append(t["tag"])
    orgs = []
    for i in sorted(mine, key=lambda i: ents[i]["name"].lower()):
        e = ents[i]
        mine_claims = [c for c in claims if i in (c["subject_id"], c["object_id"])]
        orgs.append({
            "id": i, "name": e["name"], "type": e["type"], "added_by": e["added_by"],
            "ids": [s for s, _ in store.identifiers(i)], "links": degree[i],
            "board_now": sum(1 for c in mine_claims if c["predicate"] in BOARD and c["object_id"] == i and not c["end"]),
            "money": sum(1 for c in mine_claims if c["predicate"] in MONEY),
            "mission": _mission(facts[i]),
            "leaning": _leaning(facts[i]),
            "tags": tags[i],
        })
    return {
        "counts": store.counts(),
        "people": sum(1 for e in ents.values() if e["type"] == "person"),
        "organisations": sum(1 for e in ents.values() if e["type"] == "org"),
        "sources": Counter(c["source"] for c in claims).most_common(),
        "kinds": Counter(c["predicate"] for c in claims).most_common(),
        "ended": sum(1 for c in claims if c["end"] and c["predicate"] not in MONEY),
        "reviewed": Counter(c["review"] for c in claims),
        "boards": boards, "shared": shared,
        "money": [_claim(c) for c in money[:200]], "money_total": len(money),
        "control": [_claim(c) for c in control[:200]],
        "mine": orgs,
    }


MISSION_ORDER = ("activities", "summary", "description", "objects")
GENERIC = re.compile(r"^(an? )?((british|uk|united kingdom|english|london|scottish|welsh)[- ]based )?"
                     r"((british|uk|english|scottish|welsh) )?(think[- ]?tank|organi[sz]ation|charity|company)"
                     r"( (in|of|based in|from) (the )?(uk|united kingdom|england|london|britain))?\.?$", re.I)


def _mission(facts: list) -> dict | None:
    """What an organisation does, preferring its own words (Charity Commission), then
    Wikipedia's first sentences, then Wikidata's description; generic labels are skipped."""
    for kind in MISSION_ORDER:
        for f in facts:
            if f["kind"] != kind or GENERIC.match(f["value"].strip()):
                continue
            text = f["value"]
            if kind == "summary":
                sentences = re.split(r"(?<=[.!?])\s+", text)
                text = " ".join(sentences[:2])
            if sum(c.isupper() for c in text) > 0.6 * sum(c.isalpha() for c in text):
                text = text.capitalize()  # legal objects are often all capitals
            return {"text": text, "source": f["source"], "kind": kind}
    return None


def _leaning(facts: list) -> list[dict]:
    """Political descriptions, structured ones (Wikidata) first, then terms in Wikipedia's text."""
    order = {"alignment": 0, "ideology": 1, "described_as": 2}
    out, seen = [], set()
    for f in sorted((f for f in facts if f["kind"] in order), key=lambda f: order[f["kind"]]):
        if f["value"].lower() in seen:
            continue
        seen.add(f["value"].lower())
        out.append({"value": f["value"], "kind": f["kind"], "source": f["source"], "quote": f["quote"]})
    return out


def entity_list(store: Store, q: str, type_: str, limit: int) -> list[dict]:
    q = q.strip().lower()
    degree = Counter()
    for c in store.claims():
        degree[c["subject_id"]] += 1
        degree[c["object_id"]] += 1
    rows = [e for e in store.entities() if (not q or q in e["name"].lower()) and (not type_ or e["type"] == type_)]
    rows.sort(key=lambda e: (-degree[e["id"]], e["name"].lower()))
    return [{"id": e["id"], "name": e["name"], "type": e["type"], "status": e["status"],
             "added_by": e["added_by"], "links": degree[e["id"]]} for e in rows[:limit]]


def entity_detail(store: Store, eid: int) -> dict:
    e = store.entity(eid)
    if e is None:
        raise AppError(404, "No such entity (it may have been merged or removed).")
    claims = [c for c in store.claims(include_rejected=True) if eid in (c["subject_id"], c["object_id"])]
    return {"id": e["id"], "name": e["name"], "type": e["type"], "status": e["status"],
            "added_by": e["added_by"], "created_at": e["created_at"], "ids": _ids(store, eid),
            "notes": [dict(n) for n in store.notes(entity_id=eid)],
            "facts": [dict(f) for f in store.facts(eid)],
            "tags": [t["tag"] for t in store.tags(eid)],
            "all_tags": sorted({t["tag"] for t in store.tags()}),
            "claims": [_claim(c, store) for c in sorted(claims, key=lambda c: (c["predicate"], c["id"]))]}


def duplicates(store: Store) -> list[dict]:
    dismissed = store.dismissed_duplicates()
    out = []

    def add(a, b, why):
        if frozenset((a["id"], b["id"])) in dismissed:
            return
        def side(e):
            return {"id": e["id"], "name": e["name"], "ids": store.id_text(e["id"], ", "),
                    "id_list": [{"scheme": s, "value": v} for s, v in store.identifiers(e["id"])]}
        out.append({"a": side(a), "b": side(b), "why": why})
    for a, b in possible_controlling_bodies(store):
        add(b, a, "a controlling body in Companies House whose name contains the other's")
    for a, b in possible_org_duplicates(store):
        add(a, b, "same organisation name; one was named in free text with no ID")
    for a, b, shared in possible_duplicates(store):
        add(a, b, "same name, both linked to: " + "; ".join(shared[:3]) + (" …" if len(shared) > 3 else ""))
    return out


def history(store: Store, limit: int) -> list[dict]:
    rows = store.reviews()[-limit:]
    return [{"id": r["id"], "at": r["at"], "action": r["action"], "target_type": r["target_type"],
             "target_id": r["target_id"], "detail": json.loads(r["detail"])} for r in reversed(rows)]


# ---- background jobs -----------------------------------------------------

@dataclass
class Job:
    id: str
    kind: str
    project: str
    state: str = "running"  # running, done, failed
    progress: list[str] = field(default_factory=list)
    result: object = None
    error: str | None = None
    internal: object = None  # suggestions or mentions kept for decisions; not sent to the page

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "project": self.project, "state": self.state,
                "progress": self.progress[-12:], "result": self.result, "error": self.error}


class Jobs:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def get(self, jid: str) -> Job:
        job = self.jobs.get(jid)
        if job is None:
            raise AppError(404, "No such job. Jobs are kept only while the app is running.")
        return job

    def start(self, kind: str, project: str, params: dict) -> Job:
        target = {"expand": self._expand, "suggest": self._suggest, "mentions": self._mentions,
                  "profile": self._profile}.get(kind)
        if target is None:
            raise AppError(400, "Unknown job.")
        with self.lock:
            if any(j.state == "running" and j.project == project for j in self.jobs.values()):
                raise AppError(409, "A job is already running for this project; wait for it to finish.")
            job = Job(uuid.uuid4().hex[:12], kind, project)
            self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, target, params), daemon=True).start()
        return job

    def _run(self, job: Job, target, params: dict) -> None:
        try:
            target(job, params)
            job.state = "done"
        except Exception as e:  # reported to the page; nothing is half-written (each change is its own transaction)
            job.state, job.error = "failed", f"{type(e).__name__}: {e}"

    def _expand(self, job: Job, params: dict) -> None:
        depth = int(params.get("depth", 1))
        if depth not in (1, 2, 3):
            raise ValueError("depth must be 1, 2 or 3")
        args = ["expand", "--depth", str(depth), "--max-lookups", str(int(params.get("max_lookups", 100))),
                "-p", job.project]
        if params.get("source"):
            args += ["-s", str(params["source"])]
        if params.get("all"):
            args.append("--all")
        proc = subprocess.Popen([sys.executable, "-c", "from interlock.cli import app; app()", *args],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            job.progress.append(line.rstrip())
        if proc.wait() != 0:
            raise RuntimeError(job.progress[-1] if job.progress else "expand failed")
        job.result = {"summary": next((l for l in reversed(job.progress) if l.startswith(("Done", "Stopped"))), "")}

    def _profile(self, job: Job, params: dict) -> None:
        from ..cli import profile_sources
        from ..profile import fetch_profiles
        store = open_project(job.project)
        try:
            ents = [e for e in store.entities() if e["type"] == "org" and e["added_by"] in ("user", "seed")]
            job.progress.append(f"Profiling {len(ents)} organisations…")
            done, stored, warnings = fetch_profiles(
                store, profile_sources(store), ents,
                lambda n, t: (n % 10 == 0 or n == t) and job.progress.append(f"{n}/{t} organisations"))
        finally:
            store.close()
        job.progress += [f"  warning: {w}" for w in warnings[:10]]
        job.progress.append(f"Done: {stored} facts for {done} of {len(ents)} organisations.")
        job.result = {"summary": job.progress[-1]}

    def _suggest(self, job: Job, params: dict) -> None:
        from ..cli import make_sources
        from ..suggest import SOURCES, person_suggestions
        only = params.get("source") or None
        if only and only not in SOURCES:
            raise ValueError(f"suggest works with {' or '.join(SOURCES)}")
        store = open_project(job.project)
        try:
            sources = make_sources(store)
            found, failed = person_suggestions(
                store, sources, only, lambda n, t: (n % 50 == 0 or n == t) and job.progress.append(f"{n}/{t} people"))
        finally:
            store.close()
        groups: dict[tuple[int, str], list] = {}
        for sg in found:
            groups.setdefault((sg.entity["id"], sg.source), []).append(sg)
        job.internal = list(groups.values())
        job.result = {"failed": failed, "groups": [
            {"index": i, "entity": {"id": g[0].entity["id"], "name": g[0].entity["name"]}, "source": g[0].source,
             "candidates": [{"label": s.ref.label, "scheme": s.ref.scheme, "value": s.ref.value,
                             "description": s.ref.description, "reason": s.reason, "held_by": s.held_by} for s in g],
             "decided": None}
            for i, g in enumerate(job.internal)]}

    def _mentions(self, job: Job, params: dict) -> None:
        from ..cli import make_sources
        from ..mentions import find_mentions
        store = open_project(job.project)
        try:
            orgs = [e for e in store.entities() if e["type"] == "org" and e["added_by"] in ("user", "seed")]
            job.progress.append(f"Looking for {len(orgs)} organisations in the Commons and Lords registers…")
            results, warnings = find_mentions(store, make_sources(store)["parliament"], orgs)
        finally:
            store.close()
        job.internal = {m.org["id"]: m for m in results}
        job.result = {"warnings": warnings, "orgs": [
            {"org": {"id": m.org["id"], "name": m.org["name"]}, "people": m.people, "decided": None,
             "rows": [{"member": r[0], "predicate": r[1], "named": r[2], "quote": r[3]} for r in m.rows]}
            for m in results]}


# ---- actions ---------------------------------------------------------------

def act(jobs: Jobs, path: str, body: dict) -> dict:
    project = body.get("project")
    if path == "jobs":
        return jobs.start(str(body.get("kind")), open_project(project).path.parent.name, body.get("params") or {}).public()
    store = open_project(project)
    try:
        if path == "claim/review":
            state = body.get("state")
            if state not in ("confirmed", "rejected", "machine"):
                raise AppError(400, "state must be confirmed, rejected or machine")
            store.set_claim_review(int(body["id"]), state, reason=body.get("reason") or "via app")
            return {"ok": True}
        if path == "merge":
            keep, drop = int(body["keep"]), int(body["drop"])
            if store.entity(keep) is None or store.entity(drop) is None:
                raise AppError(404, "One of those entities no longer exists.")
            store.merge(keep, drop, reason=body.get("reason") or "via app")
            return {"ok": True, "id": keep}
        if path == "duplicates/dismiss":
            store.dismiss_duplicate(int(body["a"]), int(body["b"]))
            return {"ok": True}
        if path == "entity/remove":
            eid = int(body["id"])
            if store.entity(eid) is None:
                raise AppError(404, "No such entity.")
            return {"ok": True, **store.remove_entity(eid)}
        if path == "note":
            nid = store.add_note(str(body.get("text", ""))[:5000],
                                 entity_id=body.get("entity_id"), claim_id=body.get("claim_id"))
            return {"ok": True, "id": nid}
        if path == "tag":
            eid, tag = int(body["id"]), str(body.get("tag", ""))
            if body.get("remove"):
                store.remove_tag(eid, tag)
            else:
                try:
                    store.add_tag(eid, tag)
                except KeyError:
                    raise AppError(404, "No such entity.")
            return {"ok": True, "tags": [t["tag"] for t in store.tags(eid)]}
        if path == "note/delete":
            store.delete_note(int(body["id"]))
            return {"ok": True}
        if path == "suggest/decide":
            job = jobs.get(str(body["job"]))
            group = job.internal[int(body["index"])]
            item = job.result["groups"][int(body["index"])]
            eid = group[0].entity["id"]
            if body.get("reject"):
                for sg in group:
                    store.reject_suggestion(eid, sg.ref)
                item["decided"] = "rejected"
                return {"ok": True}
            picks = [int(i) for i in body.get("picks", [])]
            if not picks or any(not 0 <= i < len(group) for i in picks):
                raise AppError(400, "Pick at least one of the listed IDs.")
            for i in picks:
                if store.entity(eid) is None:
                    break
                eid = store.confirm(eid, group[i].ref, how="suggest (app)")
            item["decided"] = "confirmed"
            return {"ok": True, "id": eid}
        if path == "mentions/decide":
            from ..mentions import confirm_mentions, reject_mentions
            job = jobs.get(str(body["job"]))
            oid = int(body["org"])
            m = job.internal.get(oid)
            if m is None:
                raise AppError(404, "That organisation isn't in this job's results.")
            item = next(o for o in job.result["orgs"] if o["org"]["id"] == oid)
            if body.get("decision") == "confirm":
                n = confirm_mentions(store, oid, m.claims)
                item["decided"] = "confirmed"
                return {"ok": True, "added": n}
            if body.get("decision") == "reject":
                reject_mentions(store, oid, m.claims)
                item["decided"] = "rejected"
                return {"ok": True}
            raise AppError(400, "decision must be confirm or reject")
        raise AppError(404, "Unknown action.")
    except (KeyError, ValueError, TypeError) as e:
        raise AppError(400, f"Bad request: {e}")
    finally:
        store.close()


def view(path: str, qs: dict) -> object:
    one = {k: v[0] for k, v in qs.items()}
    if path == "projects":
        return projects()
    store = open_project(one.get("project"))
    try:
        if path == "overview":
            return overview(store)
        if path == "entities":
            return entity_list(store, one.get("q", ""), one.get("type", ""), min(int(one.get("limit", 200)), 2000))
        if path == "entity":
            return entity_detail(store, int(one["id"]))
        if path == "duplicates":
            return duplicates(store)
        if path == "history":
            return history(store, min(int(one.get("limit", 200)), 2000))
        raise AppError(404, "Unknown view.")
    except (KeyError, ValueError) as e:
        raise AppError(400, f"Bad request: {e}")
    finally:
        store.close()


# ---- server ------------------------------------------------------------------

def make_server(port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    token = token or secrets.token_urlsafe(16)
    prefix = f"/{token}"
    jobs = Jobs()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # no request logging: paths carry the token
            pass

        def _send(self, status: int, body: bytes, ctype: str, csp: str | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if csp:
                self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, default=str).encode(), "application/json")

        def _origin_ok(self) -> bool:
            port = self.server.server_address[1]
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if self.headers.get("Host") not in allowed:
                return False  # stops DNS-rebinding pages reaching us under another name
            origin = self.headers.get("Origin")
            return origin is None or origin in {f"http://{h}" for h in allowed}

        def _route(self) -> tuple[str, dict] | None:
            u = urlsplit(self.path)
            if u.path != prefix and not u.path.startswith(prefix + "/"):
                return None
            return u.path[len(prefix):].lstrip("/"), parse_qs(u.query)

        def do_GET(self):
            r = self._route()
            if r is None or not self._origin_ok():
                return self._send(404, b"Not found", "text/plain")
            path, qs = r
            try:
                if path == "":
                    return self._send(200, _asset("index.html"), "text/html; charset=utf-8", APP_CSP)
                if path in ("app.js", "app.css"):
                    ctype = "text/javascript" if path.endswith(".js") else "text/css"
                    return self._send(200, _asset(path), f"{ctype}; charset=utf-8")
                if path == "graph":
                    store = open_project(qs.get("project", [None])[0])
                    try:
                        page = render_page(graph_data(store), None)
                    finally:
                        store.close()
                    return self._send(200, page.encode(), "text/html; charset=utf-8",
                                      VIEWER_CSP + "; frame-ancestors 'self'")
                if path.startswith("api/jobs/"):
                    return self._json(200, jobs.get(path[len("api/jobs/"):]).public())
                if path.startswith("api/"):
                    return self._json(200, view(path[4:], qs))
            except AppError as e:
                return self._json(e.status, {"error": str(e)})
            return self._send(404, b"Not found", "text/plain")

        def do_POST(self):
            r = self._route()
            if r is None or not self._origin_ok():
                return self._send(404, b"Not found", "text/plain")
            path, _ = r
            if self.headers.get("X-Interlock-Token") != token:
                return self._json(403, {"error": "Missing or wrong token."})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._json(415, {"error": "Send JSON."})
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._json(413, {"error": "Too large."})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict) or not path.startswith("api/"):
                    raise AppError(400, "Bad request.")
                return self._json(200, act(jobs, path[4:], body))
            except AppError as e:
                return self._json(e.status, {"error": str(e)})
            except json.JSONDecodeError:
                return self._json(400, {"error": "Bad JSON."})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.jobs = jobs
    return server, token


def serve(port: int = 0, open_browser: bool = True, echo=print) -> None:
    server, token = make_server(port)
    url = f"http://127.0.0.1:{server.server_address[1]}/{token}/"
    echo(f"Interlock app running at {url}")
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
