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
    assert store.identifiers(eid) == [("wikidata", "Q9000001")]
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


def test_name_key_ignores_titles_and_order():
    from interlock.graph import name_key
    assert name_key("SMITH, Anna Maria") == ("anna", "smith")
    assert name_key("Dame Anna Smith DBE") == ("anna", "smith")
    assert name_key("Prof. Sir Anna B. Smith") == ("anna", "smith")
    assert name_key("Smith") is None


def test_possible_duplicates_need_a_shared_link(store):
    from interlock.graph import possible_duplicates
    from interlock.model import FoundClaim, Ref

    org = Ref("cc-charity", "1900001", "Example Gallery Trust", "org")
    other_org = Ref("ch-company", "09999999", "Unrelated Ltd", "org")
    trustee = Ref("cc-trustee", "71", "Dame Example Person", "person")
    officer = Ref("ch-officer", "OFF-1", "Example Person", "person")
    namesake = Ref("ch-officer", "OFF-2", "Example Person", "person")

    def c(s, o, n):
        return FoundClaim(subject=s, predicate="trustee_of", object=o, source="t", record_id=n,
                          licence="x", url="")
    store.add_claims([c(trustee, org, "1"), c(officer, org, "2"), c(namesake, other_org, "3")])
    pairs = possible_duplicates(store)
    assert len(pairs) == 1
    a, b, shared = pairs[0]
    assert {a["name"], b["name"]} == {"Dame Example Person", "Example Person"}
    assert shared == ["Example Gallery Trust"]
    assert store.counts()["entities"] == 5  # nothing merged


def test_attribution_statements():
    from interlock.licences import attribution_text
    text = attribution_text({"parliament", "charity-commission"})
    assert "Contains Parliamentary information licensed under the Open Parliament Licence v3.0." in text
    assert "Open Government Licence v3.0" in text
    assert "unknown-source" in attribution_text({"unknown-source"})


def test_org_duplicates_suggested_only_with_free_text(store):
    from interlock.graph import possible_org_duplicates
    from interlock.model import FoundClaim, Ref
    mp = Ref("parl-member", "1", "Member", "person")
    text_org = Ref("parl-text", "1/example holdings", "Example Holdings Ltd", "org")
    company = Ref("ch-company", "09000001", "EXAMPLE HOLDINGS LIMITED", "org")
    company2 = Ref("ch-company", "09000002", "Example Holdings Ltd", "org")

    def c(s, o, n):
        return FoundClaim(subject=s, predicate="paid_by", object=o, source="t", record_id=n, licence="x", url="")
    store.add_claims([c(mp, text_org, "1"), c(mp, company, "2"), c(mp, company2, "3")])
    pairs = {frozenset((a["name"], b["name"])) for a, b in possible_org_duplicates(store)}
    # text org pairs with both companies; the two registered companies are not paired
    assert pairs == {frozenset(("Example Holdings Ltd", "EXAMPLE HOLDINGS LIMITED")),
                     frozenset(("Example Holdings Ltd", "Example Holdings Ltd"))}
    assert len(possible_org_duplicates(store)) == 2


def test_entity_can_hold_two_ids_from_one_scheme(store):
    from interlock.model import Ref
    eid = store.add_entity("Person A", "person")
    store.confirm(eid, Ref("ch-officer", "OFF-1", "Person A", "person"))
    store.confirm(eid, Ref("ch-officer", "OFF-2", "Person A", "person"))
    assert store.identifiers(eid) == [("ch-officer", "OFF-1"), ("ch-officer", "OFF-2")]


def test_boards_leave_out_corporate_directors_and_ended_seats(store):
    from fakes import FOUNDATION, GALLERY, MEDIA
    from interlock.graph import shared_boards
    from interlock.model import FoundClaim, Ref
    agent = Ref("ch-officer", "CORP-1", "Example Secretarial Services Ltd", "org")
    person = Ref("ch-officer", "OFF-9", "Person Z", "person")
    def seat(who, org, n, end=None):
        return FoundClaim(subject=who, predicate="director_of", object=org, source="companies-house",
                          record_id=f"r{n}", licence="x", url="", end=end)
    store.add_claims([seat(agent, GALLERY, 1), seat(agent, MEDIA, 2), seat(agent, FOUNDATION, 3),
                      seat(person, GALLERY, 4), seat(person, MEDIA, 5, end="2019-01-01")])
    assert [e["name"] for e, _ in shared_boards(store)] == ["Person Z"]
    assert [e["name"] for e, _ in shared_boards(store, people_only=False)][0] == "Example Secretarial Services Ltd"
    assert shared_boards(store, current=True) == []


def test_controlling_body_suggested_as_same_organisation(store):
    from interlock.graph import possible_controlling_bodies
    from interlock.model import FoundClaim, Ref
    museum = store.add_entity("Examplar", "org")
    store.confirm(museum, Ref("wikidata", "Q9000500", "Examplar", "org"))
    body = Ref("ch-psc", "PSC-1", "The Board of Trustees of the Examplar Gallery", "org")
    trading = Ref("ch-company", "09000500", "Examplar Enterprises Ltd", "org")
    gallery = Ref("ch-company", "09000501", "The Gallery Ltd", "org")
    store.add_claims([
        FoundClaim(subject=body, predicate="has_significant_control_over", object=trading,
                   source="companies-house", record_id="p1", licence="x", url=""),
        FoundClaim(subject=Ref("ch-officer", "O1", "Person A", "person"), predicate="director_of",
                   object=gallery, source="companies-house", record_id="p2", licence="x", url=""),
    ])
    pairs = [(a["name"], b["name"]) for a, b in possible_controlling_bodies(store)]
    # Not the trading company (extra word) and not "The Gallery Ltd" (only a generic word).
    assert pairs == [("The Board of Trustees of the Examplar Gallery", "Examplar")]
