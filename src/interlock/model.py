"""Shared types passed between sources, the store and the CLI."""

from __future__ import annotations

from dataclasses import dataclass, field

ENTITY_TYPES = ("person", "org", "unknown")

# Entity status:
#   pending     typed by the user, not yet matched to any source ID
#   confirmed   a person matched it to a source ID
#   identified  found by `expand` through a source ID (no name matching involved)
#   no_match    a person said none of the candidates is right
ENTITY_STATUSES = ("pending", "confirmed", "identified", "no_match")

# Claim review state: machine-found, confirmed by a person, or rejected.
REVIEW_STATES = ("machine", "confirmed", "rejected")

CONFIDENCE = ("low", "medium", "high")


@dataclass(frozen=True)
class Ref:
    """A pointer to an entity in an outside source."""

    scheme: str  # e.g. "wikidata"
    value: str  # e.g. "Q42"
    label: str
    type: str = "unknown"
    description: str = ""


@dataclass(frozen=True)
class Candidate:
    """A possible match for a name, offered to a person to confirm."""

    ref: Ref
    score: float  # 0..1, the source's own ranking turned into a number


@dataclass(frozen=True)
class FoundClaim:
    """A link reported by a source, always stated person/org -> org.

    `subject` and `object` are Refs; the store turns them into entity rows.
    """

    subject: Ref
    predicate: str
    object: Ref
    source: str
    record_id: str
    licence: str
    url: str
    confidence: str = "medium"
    start: str | None = None
    end: str | None = None
    quote: str | None = None
    extra: dict = field(default_factory=dict)
