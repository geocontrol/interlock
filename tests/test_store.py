import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from fakes import EDGES, HOLDINGS, PERSON_A, claim
from interlock.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "p" / "interlock.db")
    yield s
    s.close()


def test_add_and_confirm_writes_review_entries(store):
    eid = store.add_entity("Person A", "person", "trustee")
    store.confirm(eid, PERSON_A)
    assert store.entity(eid)["status"] == "confirmed"
    assert store.identifiers(eid) == {"wikidata": "Q9000001"}
    assert [r["action"] for r in store.reviews()] == ["add", "confirm"]


def test_empty_name_rejected(store):
    with pytest.raises(ValueError):
        store.add_entity("   ")


def test_reviews_are_append_only(store):
    store.add_entity("Person A")
    with pytest.raises(sqlite3.DatabaseError):
        store.db.execute("UPDATE reviews SET actor = 'someone else'")
    with pytest.raises(sqlite3.DatabaseError):
        store.db.execute("DELETE FROM reviews")


def test_same_name_is_never_merged_automatically(store):
    a = store.add_entity("Person A")
    b = store.add_entity("Person A")
    assert a != b
    assert len(store.find_entities("Person A")) == 2


def test_confirming_a_known_id_merges_into_the_older_entity(store):
    store.add_claims([claim(*EDGES[0], 0)])  # creates Person A via expand
    found = store.entity_for_ref(PERSON_A)
    typed = store.add_entity("Person A")
    kept = store.confirm(typed, PERSON_A)
    assert kept == found
    assert store.entity(typed) is None
    assert store.entity(kept)["status"] == "confirmed"
    assert any(r["action"] == "merge" for r in store.reviews())


def test_claims_are_deduplicated_and_entities_reused(store):
    found = [claim(*e, n) for n, e in enumerate(EDGES)]
    assert store.add_claims(found) == (5, 6)
    assert store.add_claims(found) == (0, 0)
    assert store.entity(store.entity_for_ref(HOLDINGS))["status"] == "identified"


def test_rejected_claims_hidden(store):
    store.add_claims([claim(*EDGES[0], 0)])
    cid = store.claims()[0]["id"]
    store.set_claim_review(cid, "rejected", "wrong person")
    assert store.claims() == []
    assert len(store.claims(include_rejected=True)) == 1


def test_cache_expires_after_30_days(store):
    store.cache_put("k", "v")
    assert store.cache_get("k") == "v"
    old = (datetime.now(UTC) - timedelta(days=31)).isoformat(timespec="seconds")
    store.db.execute("UPDATE cache SET fetched_at = ?", (old,))
    assert store.cache_get("k") is None
    assert store.sweep_cache() == 1
    assert store.counts()["cache"] == 0
