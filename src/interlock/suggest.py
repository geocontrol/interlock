"""Suggest matches between people in a project and registers they aren't linked to yet.

Matching is by name, so every suggestion is only that: a person confirms or rejects each
one. A confirmed suggestion adds the register's ID to the person (like `resolve`), so the
next `expand` follows it. Rejections are remembered in the review log.
"""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Row

from .graph import TITLES, name_key
from .model import Ref
from .sources.base import SourceError
from .store import Store

# Registers worth checking people against by name. Companies House and the Charity
# Commission are reached by ID through `expand`, so they aren't searched here.
SOURCES = ("parliament", "electoral-commission")
PEER_TITLES = ("lord", "baroness", "viscount", "earl", "countess", "duke", "duchess", "marquess", "lady")


@dataclass
class Suggestion:
    entity: Row
    ref: Ref
    source: str
    reason: str
    held_by: int | None = None  # another entity in the project that already has this ID


def _peer_surname(label: str) -> str | None:
    """'Lord Smith of Finsbury' -> 'smith'. None if the label isn't a peer's title."""
    words = "".join(c if c.isalnum() else " " for c in label.lower()).split()
    if not words or words[0] not in PEER_TITLES:
        return None
    rest = [w for w in words if w not in TITLES and w not in PEER_TITLES]
    return rest[0] if rest else None


def person_suggestions(store: Store, sources: dict, only: str | None = None,
                       progress=None) -> tuple[list[Suggestion], int]:
    """Suggestions for every person without an ID from each register. Returns the
    suggestions and the number of lookups that failed."""
    rejected = store.rejected_suggestions()
    names = [s for s in (only,) if s] or [s for s in SOURCES if s in sources]
    people = [e for e in store.entities() if e["type"] == "person"]
    out: list[Suggestion] = []
    failed = 0
    for n, ent in enumerate(people, 1):
        if progress:
            progress(n, len(people))
        key = name_key(ent["name"])
        if not key:
            continue
        held = {sc for sc, _ in store.identifiers(ent["id"])}
        for name in names:
            src = sources[name]
            if held & set(src.schemes):
                continue  # already linked to this register
            try:
                cands = src.search(f"{key[0]} {key[1]}", "person")
            except SourceError:
                failed += 1
                continue
            for c in cands:
                ref = c.ref
                if ref.type == "org" or (ent["id"], ref.scheme, ref.value) in rejected:
                    continue
                if name_key(ref.label) == key:
                    reason = "same first and last name"
                elif name == "parliament" and _peer_surname(ref.label) == key[1]:
                    reason = "a peer with the same surname, found by Parliament's search for this name: check the first names"
                else:
                    continue
                other = store.entity_for_ref(ref)
                out.append(Suggestion(ent, ref, name, reason, other if other != ent["id"] else None))
    return out, failed
