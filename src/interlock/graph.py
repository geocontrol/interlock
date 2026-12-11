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


def shared_boards(store: Store, min_orgs: int = 2) -> list[tuple[Row, list[str]]]:
    """People linked to at least `min_orgs` organisations by a board or leadership role."""
    roles = {"board_member_of", "chair_of", "chief_executive_of", "director_of", "trustee_of"}
    seats: dict[int, set[str]] = defaultdict(set)
    for c in store.claims():
        if c["predicate"] in roles:
            seats[c["subject_id"]].add(c["object_name"])
    out = []
    for pid, orgs in seats.items():
        if len(orgs) >= min_orgs:
            out.append((store.entity(pid), sorted(orgs)))
    return sorted(out, key=lambda x: (-len(x[1]), x[0]["name"]))
