"""One SQLite file per project.

Tables (see docs/retention.md for what each holds and how long):
  entities     people and organisations
  identifiers  source IDs for an entity (wikidata Q-number, company number ...)
  candidates   possible matches waiting for a person to confirm
  claims       links between entities, each with its provenance
  reviews      append-only log of human decisions and other audited actions
  cache        source responses, kept 30 days
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterator

from .model import Candidate, FoundClaim, Ref

CACHE_DAYS = 30
ACTOR = "local-user"  # local tool, single user; a hosted version records a user id here

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'unknown',
  hint TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  added_by TEXT NOT NULL,              -- 'user' or the source that found it
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS identifiers (
  entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  scheme TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (scheme, value)
);
CREATE INDEX IF NOT EXISTS identifiers_entity ON identifiers(entity_id);
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY,
  entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  scheme TEXT NOT NULL,
  value TEXT NOT NULL,
  label TEXT NOT NULL,
  type TEXT NOT NULL,
  description TEXT,
  score REAL NOT NULL,
  UNIQUE (entity_id, scheme, value)
);
CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY,
  subject_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  predicate TEXT NOT NULL,
  object_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  start TEXT,
  end TEXT,
  source TEXT NOT NULL,
  record_id TEXT NOT NULL,
  url TEXT,
  quote TEXT,
  licence TEXT NOT NULL,
  confidence TEXT NOT NULL,
  review TEXT NOT NULL DEFAULT 'machine',
  retrieved TEXT NOT NULL,
  UNIQUE (subject_id, predicate, object_id, source, record_id)
);
CREATE INDEX IF NOT EXISTS claims_subject ON claims(subject_id);
CREATE INDEX IF NOT EXISTS claims_object ON claims(object_id);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id INTEGER,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
  BEGIN SELECT RAISE(ABORT, 'reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_delete BEFORE DELETE ON reviews
  BEGIN SELECT RAISE(ABORT, 'reviews is append-only'); END;
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY,
  entity_id INTEGER REFERENCES entities(id) ON DELETE CASCADE,
  claim_id INTEGER REFERENCES claims(id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  CHECK ((entity_id IS NULL) <> (claim_id IS NULL))
);
CREATE INDEX IF NOT EXISTS notes_entity ON notes(entity_id);
CREATE INDEX IF NOT EXISTS notes_claim ON notes(claim_id);
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY,
  entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                  -- description, activities, objects, summary, alignment, ideology, described_as, website
  value TEXT NOT NULL,
  source TEXT NOT NULL,
  record_id TEXT NOT NULL,
  url TEXT,
  quote TEXT,
  licence TEXT NOT NULL,
  retrieved TEXT NOT NULL,
  UNIQUE (entity_id, kind, source, value)
);
CREATE INDEX IF NOT EXISTS facts_entity ON facts(entity_id);
CREATE TABLE IF NOT EXISTS tags (
  entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  tag TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (entity_id, tag)
);
CREATE TABLE IF NOT EXISTS cache (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  fetched_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)  # the app and a background job may write at once
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.sweep_cache()

    def close(self) -> None:
        self.db.close()

    # ---- audit -------------------------------------------------------
    def _audit(self, action: str, target_type: str, target_id: int | None, **detail) -> None:
        """Write a review entry. Call inside the same transaction as the change."""
        self.db.execute(
            "INSERT INTO reviews (at, actor, action, target_type, target_id, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (now(), ACTOR, action, target_type, target_id, json.dumps(detail, sort_keys=True)),
        )

    def reviews(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM reviews ORDER BY id").fetchall()

    # ---- entities ----------------------------------------------------
    def add_entity(self, name: str, type: str = "unknown", hint: str | None = None,
                   added_by: str = "user") -> int:
        name = name.strip()
        if not name:
            raise ValueError("A name is needed.")
        with self.db:
            cur = self.db.execute(
                "INSERT INTO entities (name, type, hint, status, added_by, created_at)"
                " VALUES (?, ?, ?, 'pending', ?, ?)",
                (name, type, hint, added_by, now()),
            )
            eid = cur.lastrowid
            self._audit("add", "entity", eid, name=name, type=type, hint=hint, added_by=added_by)
        return eid

    def entity(self, eid: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM entities WHERE id = ?", (eid,)).fetchone()

    def entities(self, status: str | None = None) -> list[sqlite3.Row]:
        if status:
            return self.db.execute(
                "SELECT * FROM entities WHERE status = ? ORDER BY id", (status,)
            ).fetchall()
        return self.db.execute("SELECT * FROM entities ORDER BY id").fetchall()

    def find_entities(self, text: str) -> list[sqlite3.Row]:
        """Look up entities by id, by source id (e.g. Q42) or by name (case-insensitive)."""
        text = text.strip()
        if text.isdigit():
            row = self.entity(int(text))
            return [row] if row else []
        rows = self.db.execute(
            "SELECT e.* FROM entities e JOIN identifiers i ON i.entity_id = e.id WHERE i.value = ?",
            (text,),
        ).fetchall()
        if rows:
            return rows
        return self.db.execute(
            "SELECT * FROM entities WHERE lower(name) = lower(?) ORDER BY id", (text,)
        ).fetchall()

    def identifiers(self, eid: int) -> list[tuple[str, str]]:
        """Every (scheme, value) for an entity. One entity can hold several IDs from the
        same scheme, e.g. two Companies House officer IDs for one person."""
        rows = self.db.execute(
            "SELECT scheme, value FROM identifiers WHERE entity_id = ? ORDER BY scheme, value", (eid,)
        ).fetchall()
        return [(r["scheme"], r["value"]) for r in rows]

    def id_text(self, eid: int, sep: str = " ") -> str:
        return sep.join(f"{s}:{v}" for s, v in self.identifiers(eid))

    def entity_for_ref(self, ref: Ref) -> int | None:
        row = self.db.execute(
            "SELECT entity_id FROM identifiers WHERE scheme = ? AND value = ?",
            (ref.scheme, ref.value),
        ).fetchone()
        return row["entity_id"] if row else None

    # ---- resolving ---------------------------------------------------
    def set_candidates(self, eid: int, candidates: list[Candidate]) -> None:
        with self.db:
            self.db.execute("DELETE FROM candidates WHERE entity_id = ?", (eid,))
            self.db.executemany(
                "INSERT OR IGNORE INTO candidates"
                " (entity_id, scheme, value, label, type, description, score)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (eid, c.ref.scheme, c.ref.value, c.ref.label, c.ref.type,
                     c.ref.description, c.score)
                    for c in candidates
                ],
            )

    def candidates(self, eid: int) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM candidates WHERE entity_id = ? ORDER BY score DESC, id", (eid,)
        ).fetchall()

    def confirm(self, eid: int, ref: Ref, how: str = "picked") -> int:
        """A person says entity `eid` is `ref`. Returns the surviving entity id.

        If another entity already holds this source ID, the two are merged into the
        older one, because a person has just confirmed they are the same.
        """
        with self.db:
            existing = self.entity_for_ref(ref)
            if existing is not None and existing != eid:
                keep, drop = sorted((existing, eid))
                self._merge(keep, drop)
                eid = keep
            else:
                self.db.execute(
                    "INSERT OR IGNORE INTO identifiers (entity_id, scheme, value) VALUES (?, ?, ?)",
                    (eid, ref.scheme, ref.value),
                )
            row = self.entity(eid)
            new_type = row["type"] if row["type"] != "unknown" else ref.type
            self.db.execute(
                "UPDATE entities SET status = 'confirmed', type = ? WHERE id = ?", (new_type, eid)
            )
            self.db.execute("DELETE FROM candidates WHERE entity_id = ?", (eid,))
            self._audit("confirm", "entity", eid, scheme=ref.scheme, value=ref.value,
                        label=ref.label, how=how)
        return eid

    def link_identifier(self, eid: int, ref: Ref, via: str) -> int | None:
        """Attach another source's ID to an entity, as stated by a source (e.g. Wikidata
        records a company number). Returns the id of a *different* entity that already
        holds this ID, if any: that's a possible duplicate for a person to merge, and it
        is never merged automatically."""
        with self.db:
            owner = self.entity_for_ref(ref)
            if owner is not None:
                return owner if owner != eid else None
            self.db.execute(
                "INSERT INTO identifiers (entity_id, scheme, value) VALUES (?, ?, ?)",
                (eid, ref.scheme, ref.value),
            )
            self._audit("link_id", "entity", eid, scheme=ref.scheme, value=ref.value, via=via)
        return None

    def merge(self, keep: int, drop: int, reason: str | None = None) -> None:
        """A person confirms two entities are the same. `drop` is folded into `keep`."""
        if keep == drop:
            raise ValueError("Can't merge an entity with itself.")
        if self.entity(keep) is None or self.entity(drop) is None:
            raise KeyError("No such entity.")
        with self.db:
            dropped = self.entity(drop)["name"]
            self._merge(keep, drop)
            self.db.execute(
                "UPDATE entities SET status = CASE WHEN status = 'identified' THEN 'confirmed'"
                " ELSE status END WHERE id = ?", (keep,))
            self._audit("merge_confirmed", "entity", keep, merged=drop, merged_name=dropped,
                        reason=reason)

    def reject_suggestion(self, eid: int, ref: Ref) -> None:
        """A person says entity `eid` is not `ref`. Kept in the review log so the same
        suggestion isn't made again."""
        with self.db:
            self._audit("suggestion_rejected", "entity", eid, scheme=ref.scheme, value=ref.value,
                        label=ref.label)

    def rejected_suggestions(self) -> set[tuple[int, str, str]]:
        out = set()
        for r in self.db.execute(
                "SELECT target_id, detail FROM reviews WHERE action = 'suggestion_rejected'"):
            d = json.loads(r["detail"])
            out.add((r["target_id"], d["scheme"], d["value"]))
        return out

    # ---- facts: sourced descriptions of an organisation ---------------
    def set_facts(self, eid: int, source: str, facts: list) -> int:
        """Replace what one source says about an entity (a refresh, not an append)."""
        with self.db:
            self.db.execute("DELETE FROM facts WHERE entity_id = ? AND source = ?", (eid, source))
            for f in facts:
                self.db.execute(
                    "INSERT OR IGNORE INTO facts (entity_id, kind, value, source, record_id, url, quote, licence, retrieved)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (eid, f.kind, f.value, source, f.record_id, f.url, f.quote, f.licence, now()))
            self._audit("profile", "entity", eid, source=source, facts=len(facts))
        return len(facts)

    def facts(self, eid: int | None = None) -> list[sqlite3.Row]:
        if eid is None:
            return self.db.execute("SELECT * FROM facts ORDER BY entity_id, id").fetchall()
        return self.db.execute("SELECT * FROM facts WHERE entity_id = ? ORDER BY id", (eid,)).fetchall()

    # ---- the user's own tags (organisations only) ----------------------
    def add_tag(self, eid: int, tag: str) -> bool:
        """Tag an organisation. Tags are the user's own judgement, kept apart from what sources
        say. People can't be tagged: a political label on a person is special-category data."""
        tag = " ".join(tag.split()).lower()[:60]
        if not tag:
            raise ValueError("A tag needs some text.")
        e = self.entity(eid)
        if e is None:
            raise KeyError(eid)
        if e["type"] != "org":
            raise ValueError("Only organisations can be tagged.")
        with self.db:
            cur = self.db.execute("INSERT OR IGNORE INTO tags (entity_id, tag, created_at) VALUES (?, ?, ?)",
                                  (eid, tag, now()))
            if cur.rowcount:
                self._audit("tag_added", "entity", eid, tag=tag)
        return bool(cur.rowcount)

    def remove_tag(self, eid: int, tag: str) -> bool:
        tag = " ".join(tag.split()).lower()
        with self.db:
            cur = self.db.execute("DELETE FROM tags WHERE entity_id = ? AND tag = ?", (eid, tag))
            if cur.rowcount:
                self._audit("tag_removed", "entity", eid, tag=tag)
        return bool(cur.rowcount)

    def tags(self, eid: int | None = None) -> list[sqlite3.Row]:
        if eid is None:
            return self.db.execute("SELECT * FROM tags ORDER BY tag").fetchall()
        return self.db.execute("SELECT * FROM tags WHERE entity_id = ? ORDER BY tag", (eid,)).fetchall()

    # ---- notes -------------------------------------------------------
    def add_note(self, text: str, entity_id: int | None = None, claim_id: int | None = None) -> int:
        """The user's own note on an entity or a link. Deleted with it."""
        text = text.strip()
        if not text:
            raise ValueError("A note needs some text.")
        if (entity_id is None) == (claim_id is None):
            raise ValueError("A note belongs to one entity or one link.")
        with self.db:
            cur = self.db.execute("INSERT INTO notes (entity_id, claim_id, text, created_at) VALUES (?, ?, ?, ?)",
                                  (entity_id, claim_id, text, now()))
            self._audit("note_added", "entity" if entity_id else "claim", entity_id or claim_id,
                        note=cur.lastrowid)
        return cur.lastrowid

    def notes(self, entity_id: int | None = None, claim_id: int | None = None) -> list[sqlite3.Row]:
        if entity_id is not None:
            return self.db.execute("SELECT * FROM notes WHERE entity_id = ? ORDER BY id", (entity_id,)).fetchall()
        return self.db.execute("SELECT * FROM notes WHERE claim_id = ? ORDER BY id", (claim_id,)).fetchall()

    def delete_note(self, note_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            self._audit("note_deleted", "note", note_id)

    # ---- dismissed duplicate suggestions ------------------------------
    def dismiss_duplicate(self, a: int, b: int) -> None:
        """A person says entities a and b are not the same; don't suggest them again."""
        with self.db:
            self._audit("duplicate_dismissed", "entity", min(a, b), other=max(a, b))

    def dismissed_duplicates(self) -> set[frozenset[int]]:
        out = set()
        for r in self.db.execute("SELECT target_id, detail FROM reviews WHERE action = 'duplicate_dismissed'"):
            out.add(frozenset((r["target_id"], json.loads(r["detail"])["other"])))
        return out

    def remove_entity(self, eid: int) -> dict[str, int]:
        """Hard-delete an entity, its IDs, candidates and links, then any entities left with
        no links that a source found (not ones you added or seeded). The audit entry holds
        counts, not the name."""
        with self.db:
            claims = self.db.execute(
                "SELECT COUNT(*) FROM claims WHERE subject_id = ? OR object_id = ?", (eid, eid)
            ).fetchone()[0]
            self.db.execute("DELETE FROM entities WHERE id = ?", (eid,))
            orphans = self.db.execute(
                "DELETE FROM entities WHERE added_by NOT IN ('user', 'seed') AND id NOT IN"
                " (SELECT subject_id FROM claims UNION SELECT object_id FROM claims)"
            ).rowcount
            self._audit("remove", "entity", eid, claims=claims, orphans_removed=orphans)
        return {"claims": claims, "orphans": orphans}

    def mark_no_match(self, eid: int) -> None:
        with self.db:
            self.db.execute("UPDATE entities SET status = 'no_match' WHERE id = ?", (eid,))
            self.db.execute("DELETE FROM candidates WHERE entity_id = ?", (eid,))
            self._audit("no_match", "entity", eid)

    def _merge(self, keep: int, drop: int) -> None:
        """Move everything from `drop` to `keep`. Caller holds the transaction."""
        self.db.execute(
            "UPDATE OR IGNORE identifiers SET entity_id = ? WHERE entity_id = ?", (keep, drop)
        )
        for col in ("subject_id", "object_id"):
            self.db.execute(
                f"UPDATE OR IGNORE claims SET {col} = ? WHERE {col} = ?", (keep, drop)
            )
        self.db.execute("UPDATE notes SET entity_id = ? WHERE entity_id = ?", (keep, drop))
        self.db.execute("UPDATE OR IGNORE facts SET entity_id = ? WHERE entity_id = ?", (keep, drop))
        self.db.execute("UPDATE OR IGNORE tags SET entity_id = ? WHERE entity_id = ?", (keep, drop))
        self.db.execute("DELETE FROM entities WHERE id = ?", (drop,))
        self._audit("merge", "entity", keep, merged=drop)

    # ---- claims ------------------------------------------------------
    def _ensure_entity(self, ref: Ref, source: str) -> tuple[int, bool]:
        eid = self.entity_for_ref(ref)
        if eid is not None:
            return eid, False
        cur = self.db.execute(
            "INSERT INTO entities (name, type, status, added_by, created_at)"
            " VALUES (?, ?, 'identified', ?, ?)",
            (ref.label, ref.type, source, now()),
        )
        eid = cur.lastrowid
        self.db.execute(
            "INSERT INTO identifiers (entity_id, scheme, value) VALUES (?, ?, ?)",
            (eid, ref.scheme, ref.value),
        )
        return eid, True

    def add_claims(self, found: list[FoundClaim]) -> tuple[int, int]:
        """Store claims from a source. Returns (new claims, new entities)."""
        new_claims = new_entities = 0
        retrieved = now()
        with self.db:
            for c in found:
                s, s_new = self._ensure_entity(c.subject, c.source)
                o, o_new = self._ensure_entity(c.object, c.source)
                new_entities += s_new + o_new
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO claims (subject_id, predicate, object_id, start, end,"
                    " source, record_id, url, quote, licence, confidence, retrieved)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (s, c.predicate, o, c.start, c.end, c.source, c.record_id, c.url, c.quote,
                     c.licence, c.confidence, retrieved),
                )
                new_claims += cur.rowcount
            self._audit("expand", "claims", None, source=found[0].source if found else None,
                        new_claims=new_claims, new_entities=new_entities)
        return new_claims, new_entities

    def claims(self, include_rejected: bool = False) -> list[sqlite3.Row]:
        q = """SELECT c.*, s.name AS subject_name, o.name AS object_name
               FROM claims c JOIN entities s ON s.id = c.subject_id
               JOIN entities o ON o.id = c.object_id"""
        if not include_rejected:
            q += " WHERE c.review != 'rejected'"
        return self.db.execute(q + " ORDER BY c.id").fetchall()

    def set_claim_review(self, cid: int, state: str, reason: str | None = None) -> None:
        if state not in ("confirmed", "rejected", "machine"):
            raise ValueError(f"Unknown review state: {state}")
        with self.db:
            cur = self.db.execute("UPDATE claims SET review = ? WHERE id = ?", (state, cid))
            if cur.rowcount == 0:
                raise KeyError(cid)
            self._audit("review_claim", "claim", cid, state=state, reason=reason)

    def record_export(self, kind: str, path: str, counts: dict) -> None:
        with self.db:
            self._audit("export", "project", None, kind=kind, path=path, **counts)

    def exports(self) -> list[str]:
        rows = self.db.execute("SELECT detail FROM reviews WHERE action = 'export'").fetchall()
        return sorted({json.loads(r["detail"])["path"] for r in rows})

    def counts(self) -> dict[str, int]:
        out = {}
        for t in ("entities", "identifiers", "candidates", "claims", "reviews", "cache"):
            out[t] = self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        return out

    # ---- cache -------------------------------------------------------
    def cache_get(self, key: str) -> str | None:
        row = self.db.execute("SELECT value, fetched_at FROM cache WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        if datetime.fromisoformat(row["fetched_at"]) < datetime.now(UTC) - timedelta(days=CACHE_DAYS):
            return None
        return row["value"]

    def cache_put(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO cache (key, value, fetched_at) VALUES (?, ?, ?)",
                (key, value, now()),
            )

    def sweep_cache(self) -> int:
        """Hard-delete cache entries older than CACHE_DAYS (retention rule)."""
        cutoff = (datetime.now(UTC) - timedelta(days=CACHE_DAYS)).isoformat(timespec="seconds")
        with self.db:
            cur = self.db.execute("DELETE FROM cache WHERE fetched_at < ?", (cutoff,))
        return cur.rowcount

    def iter_neighbours(self) -> Iterator[tuple[int, int, sqlite3.Row]]:
        for c in self.claims():
            yield c["subject_id"], c["object_id"], c
