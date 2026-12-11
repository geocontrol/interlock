"""Charity Commission adapter against synthetic responses (no network, no real key)."""

import httpx

from interlock.model import Ref
from interlock.sources import CharityCommission, Http
from interlock.store import Store

SEARCH = [
    {"organisation_number": 5000001, "reg_charity_number": 1900001, "group_subsid_suffix": 0,
     "charity_name": "EXAMPLE GALLERY TRUST", "reg_status": "R",
     "date_of_registration": "2001-05-01T00:00:00", "date_of_removal": None},
    {"organisation_number": 5000002, "reg_charity_number": 1900001, "group_subsid_suffix": 1,
     "charity_name": "EXAMPLE GALLERY TRUST ENDOWMENT", "reg_status": "R",
     "date_of_registration": "2001-05-01T00:00:00", "date_of_removal": None},
]
DETAILS = {"organisation_number": 5000001, "reg_charity_number": 1900001, "group_subsid_suffix": 0,
           "charity_name": "EXAMPLE GALLERY TRUST", "charity_co_reg_number": "4000001",
           "reg_status": "R"}
TRUSTEES = [
    # Person A: chair here, and also a trustee of Sample Arts Foundation
    {"name": "Person A", "is_chair": True, "date_of_appointment": "2019-01-01T00:00:00",
     "trustee_id": 71, "organisation_number": 5000009, "charity_name": "SAMPLE ARTS FOUNDATION",
     "reg_charity_number": 1900009},
    # Person B: no other trusteeships
    {"name": "Person B", "is_chair": False, "date_of_appointment": "2021-06-01T00:00:00",
     "trustee_id": 72, "organisation_number": None, "charity_name": None, "reg_charity_number": None},
    # Corporate trustee, two other charities
    {"name": "EXAMPLE TRUSTEES LIMITED", "is_chair": False, "date_of_appointment": "2015-01-01T00:00:00",
     "trustee_id": 73, "organisation_number": 5000010, "charity_name": "OTHER CHARITY ONE",
     "reg_charity_number": 1900010},
    {"name": "EXAMPLE TRUSTEES LIMITED", "is_chair": False, "date_of_appointment": "2015-01-01T00:00:00",
     "trustee_id": 73, "organisation_number": 5000011, "charity_name": "OTHER CHARITY TWO",
     "reg_charity_number": 1900011},
]
ROUTES = {
    "/register/api/searchCharityName/Example%20Gallery": SEARCH,
    "/register/api/searchCharityName/Tate": [
        {"reg_charity_number": 1900101, "group_subsid_suffix": 0, "charity_name": "SAMPLE ESTATE CHARITY", "reg_status": "R"},
        {"reg_charity_number": 1900102, "group_subsid_suffix": 0, "charity_name": "FRIENDS OF TATE EXAMPLE", "reg_status": "R"},
    ],
    "/register/api/allcharitydetailsV2/1900001/0": DETAILS,
    "/register/api/charitytrusteeinformationV2/1900001/0": TRUSTEES,
}


def make(store=None, seen=None):
    def handler(req):
        if seen is not None:
            seen.append(req)
        data = ROUTES.get(req.url.raw_path.decode())
        return httpx.Response(200, json=data) if data is not None else httpx.Response(404, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return CharityCommission(Http(store, client=client, headers={"Ocp-Apim-Subscription-Key": "test-key"},
                                  sleep=lambda s: None))


def test_search_finds_charities_and_linked_ones():
    cands = make().search("Example Gallery", type="org")
    assert [c.ref.value for c in cands] == ["1900001", "1900001-1"]
    assert cands[0].ref.scheme == "cc-charity"
    assert "registered 2001-05-01" in cands[0].ref.description
    assert "linked charity" in cands[1].ref.description


def test_search_keeps_whole_word_matches_only():
    cands = make().search("Tate", type="org")
    assert [c.ref.value for c in cands] == ["1900102"]  # not "estate"


def test_no_results_and_people_give_empty_lists():
    assert make().search("Nothing Here") == []
    assert make().search("Person A", type="person") == []


def test_trustees_chairs_and_other_trusteeships():
    claims = make().links(Ref("cc-charity", "1900001", "Example Gallery Trust", "org"))
    got = sorted((c.subject.value, c.predicate, c.object.value) for c in claims)
    assert got == [
        ("71", "chair_of", "1900001"),
        ("71", "trustee_of", "1900001"),
        ("71", "trustee_of", "1900009"),
        ("72", "trustee_of", "1900001"),
        ("73", "trustee_of", "1900001"),
        ("73", "trustee_of", "1900010"),
        ("73", "trustee_of", "1900011"),
    ]
    by = {(c.subject.value, c.object.value, c.predicate): c for c in claims}
    main = by[("71", "1900001", "trustee_of")]
    assert main.start == "2019-01-01" and main.confidence == "high"
    assert main.licence.startswith("OGL-3.0")
    assert main.url.endswith("/5000001/trustees")
    assert by[("71", "1900009", "trustee_of")].url.endswith("/5000009/trustees")
    assert by[("73", "1900010", "trustee_of")].subject.type == "org"
    assert by[("72", "1900001", "trustee_of")].subject.type == "person"


def test_same_as_gives_company_number():
    (ref,) = make().same_as(Ref("cc-charity", "1900001", "x", "org"))
    assert (ref.scheme, ref.value) == ("ch-company", "04000001")


def test_missing_charity_is_a_warning():
    cc = make()
    assert cc.links(Ref("cc-charity", "1999999", "x", "org")) == []
    assert cc.warnings == ["charity 1999999 not found"]


def test_trustee_boards_link_by_id_in_the_store(tmp_path):
    """Two charities' trustee lists name the same trustee ID: one entity, not two."""
    store = Store(tmp_path / "p" / "interlock.db")
    store.add_claims(make().links(Ref("cc-charity", "1900001", "Example Gallery Trust", "org")))
    a = store.entity_for_ref(Ref("cc-trustee", "71", "", "person"))
    linked = {c["object_name"] for c in store.claims() if c["subject_id"] == a}
    assert linked == {"EXAMPLE GALLERY TRUST", "SAMPLE ARTS FOUNDATION"}


def test_key_sent_in_header_and_not_cached(tmp_path):
    seen = []
    store = Store(tmp_path / "p" / "interlock.db")
    make(store, seen=seen).links(Ref("cc-charity", "1900001", "x", "org"))
    assert seen[0].headers["ocp-apim-subscription-key"] == "test-key"
    cached = " ".join(r[0] for r in store.db.execute("SELECT key || value FROM cache"))
    assert "test-key" not in cached
