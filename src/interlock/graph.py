"""Paths between entities over the claims graph (links treated as two-way)."""

from __future__ import annotations

from collections import defaultdict, deque
from sqlite3 import Row

from .store import Store


def adjacency(store: Store, min_confidence: str = "low") -> dict[int, list[tuple[int, Row]]]:
    order = {"low": 0, "medium": 1, "high": 2}
    floor = order[min_confidence]
    adj: dict[int, list[tuple[int, Row]]] = defaultdict(list)
    for s, o, claim in store.iter_neighbours():
        if order.get(claim["confidence"], 0) < floor:
            continue
        adj[s].append((o, claim))
        adj[o].append((s, claim))
    return adj


def shortest_paths(store: Store, a: int, b: int, max_paths: int = 5, max_depth: int = 6,
                   min_confidence: str = "low") -> list[list[Row]]:
    """All shortest paths from a to b (up to max_paths), each a list of claims."""
    if a == b:
        return []
    adj = adjacency(store, min_confidence)
    # BFS recording every parent at the shortest distance.
    dist = {a: 0}
    parents: dict[int, list[tuple[int, Row]]] = defaultdict(list)
    queue = deque([a])
    while queue:
        node = queue.popleft()
        if dist[node] >= max_depth or (b in dist and dist[node] >= dist[b]):
            continue
        for nxt, claim in adj.get(node, []):
            if nxt not in dist:
                dist[nxt] = dist[node] + 1
                queue.append(nxt)
            if dist[nxt] == dist[node] + 1:
                parents[nxt].append((node, claim))
    if b not in dist:
        return []

    paths: list[list[Row]] = []

    def walk(node: int, acc: list[Row]) -> None:
        if len(paths) >= max_paths:
            return
        if node == a:
            paths.append(list(reversed(acc)))
            return
        seen = set()
        for prev, claim in parents[node]:
            key = (prev, claim["id"])
            if key in seen:
                continue
            seen.add(key)
            walk(prev, acc + [claim])

    walk(b, [])
    return paths


def shared_boards(store: Store, min_orgs: int = 2, people_only: bool = True,
                  current: bool = False) -> list[tuple[Row, list[str]]]:
    """People linked to at least `min_orgs` organisations by a board or leadership role.

    Companies that act as directors for many others (corporate-services firms) are left
    out unless `people_only` is False. With `current`, seats with an end date don't count.
    """
    roles = {"board_member_of", "chair_of", "chief_executive_of", "director_of", "trustee_of"}
    seats: dict[int, set[str]] = defaultdict(set)
    for c in store.claims():
        if c["predicate"] in roles and not (current and c["end"]):
            seats[c["subject_id"]].add(c["object_name"])
    out = []
    for pid, orgs in seats.items():
        if len(orgs) < min_orgs:
            continue
        ent = store.entity(pid)
        if people_only and ent["type"] == "org":
            continue
        out.append((ent, sorted(orgs)))
    return sorted(out, key=lambda x: (-len(x[1]), x[0]["name"]))


TITLES = {
    "mr", "mrs", "ms", "miss", "mx", "dr", "doctor", "prof", "professor", "sir", "dame", "lord",
    "lady", "baron", "baroness", "viscount", "earl", "countess", "rt", "hon", "the", "honourable",
    "rev", "revd", "reverend", "obe", "cbe", "mbe", "kbe", "dbe", "cvo", "lvo", "kcvo", "dcvo",
    "frs", "fba", "ra", "qc", "kc", "phd", "jp", "dl", "of",
}


def name_key(name: str) -> tuple[str, str] | None:
    """(first name, surname) with titles and honours removed, for suggesting duplicates.

    'SMITH, Anna Maria' and 'Dame Anna Smith DBE' both give ('anna', 'smith').
    """
    if "," in name:
        surname, _, rest = name.partition(",")
        name = f"{rest} {surname}"
    words = [w for w in "".join(c if c.isalnum() else " " for c in name.lower()).split()
             if w not in TITLES and not w.isdigit()]
    if len(words) < 2:
        return None
    return words[0], words[-1]


def possible_duplicates(store: Store) -> list[tuple[Row, Row, list[str]]]:
    """Pairs of people with the same (first name, surname) linked to at least one of the
    same entities. Suggestions only: a person confirms each with `merge`."""
    neighbours: dict[int, set[int]] = defaultdict(set)
    for s, o, _ in store.iter_neighbours():
        neighbours[s].add(o)
        neighbours[o].add(s)
    groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for e in store.entities():
        if e["type"] == "person":
            key = name_key(e["name"])
            if key:
                groups[key].append(e)
    out = []
    for rows in groups.values():
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                shared = neighbours[a["id"]] & neighbours[b["id"]]
                if shared:
                    names = sorted(store.entity(x)["name"] for x in shared)
                    out.append((a, b, names))
    return sorted(out, key=lambda t: (-len(t[2]), t[0]["name"]))


def org_key(name: str) -> str:
    from .sources.parliament import norm
    return norm(name)


def possible_org_duplicates(store: Store) -> list[tuple[Row, Row]]:
    """Organisations with the same normalised name where at least one came from free text
    (no ID of its own), e.g. a payer named in a register and a Companies House company.
    Suggestions only."""
    text_schemes = {"parl-text"}
    groups: dict[str, list[Row]] = defaultdict(list)
    for e in store.entities():
        if e["type"] == "org":
            key = org_key(e["name"])
            if key:
                groups[key].append(e)
    out = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        schemes = {r["id"]: {sc for sc, _ in store.identifiers(r["id"])} for r in rows}
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if (schemes[a["id"]] | schemes[b["id"]]) & text_schemes:
                    out.append((a, b))
    return sorted(out, key=lambda t: t[0]["name"])


# Words that describe a governing body rather than name it ("The Board of Trustees of X").
BODY_WORDS = {"board", "of", "trustees", "trustee", "governors", "governing", "body", "council",
              "and", "for"}
# Words too common to identify an organisation on their own.
GENERIC = {"gallery", "galleries", "museum", "museums", "trust", "foundation", "art", "arts", "society",
           "fund", "group", "holdings", "trading", "enterprises", "services", "national", "royal",
           "british", "london", "england", "charity", "association", "institute", "college", "friends"}


def _core(name: str) -> set[str]:
    from .sources.parliament import norm
    return set(norm(name).split()) - BODY_WORDS


def possible_controlling_bodies(store: Store) -> list[tuple[Row, Row]]:
    """A controlling body named in Companies House's significant-control records (an ID of
    its own there, but no company number), whose name contains another organisation's
    name: 'The Board of Trustees of the Example Gallery' and 'Example Gallery'. Often the
    same body under two records. Suggestions only."""
    orgs = [e for e in store.entities() if e["type"] == "org"]
    schemes = {e["id"]: {sc for sc, _ in store.identifiers(e["id"])} for e in orgs}
    bodies = [e for e in orgs if schemes[e["id"]] == {"ch-psc"}]
    out = []
    for body in bodies:
        core_b = _core(body["name"])
        for other in orgs:
            if other["id"] == body["id"] or "ch-psc" in schemes[other["id"]]:
                continue
            core_o = _core(other["name"])
            if core_o and core_o <= core_b and core_o - GENERIC:
                out.append((body, other))
    return sorted(out, key=lambda t: (t[0]["name"], t[1]["name"]))
