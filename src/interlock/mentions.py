"""Organisations named in Parliament's registers, shared by the CLI and the app.

Matching is by name, so nothing is stored until a person confirms an organisation's matches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from sqlite3 import Row

from .model import FoundClaim
from .store import Store


@dataclass
class OrgMentions:
    org: Row
    claims: list[FoundClaim] = field(default_factory=list)
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)  # member, predicate, name as written, quote

    @property
    def people(self) -> int:
        return len({r[0] for r in self.rows})


def find_mentions(store: Store, parliament, orgs: list[Row]) -> tuple[list[OrgMentions], list[str]]:
    found, warnings = parliament.mentions([o["name"] for o in orgs])
    rejected = store.rejected_suggestions()
    out = []
    for org in orgs:
        m = OrgMentions(org)
        for c in found.get(org["name"], []):
            member, other = (c.subject, c.object) if c.subject.scheme == "parl-member" else (c.object, c.subject)
            if other.scheme == "parl-text":
                if (org["id"], other.scheme, other.value) in rejected:
                    continue
            elif store.entity_for_ref(other) == org["id"]:
                continue  # already in the project under this ID
            m.claims.append(c)
            m.rows.append((member.label, c.predicate, other.label, c.quote or ""))
        if m.rows:
            out.append(m)
    return out, warnings


def confirm_mentions(store: Store, org_id: int, claims: list[FoundClaim]) -> int:
    """Store the entries and merge the names as written into the organisation."""
    store.add_claims(claims)
    texts = {store.entity_for_ref(o) for c in claims for o in (c.subject, c.object)
             if o.scheme == "parl-text"} - {None, org_id}
    for tid in texts:
        if store.entity(tid) is not None:
            store.merge(org_id, tid, reason="mentions: confirmed register entries name this organisation")
    return len(claims)


def reject_mentions(store: Store, org_id: int, claims: list[FoundClaim]) -> None:
    for c in claims:
        for o in (c.subject, c.object):
            if o.scheme == "parl-text":
                store.reject_suggestion(org_id, o)
