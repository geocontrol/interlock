"""Companies House adapter against synthetic responses (no network, no real key)."""

import httpx
import pytest

from interlock.model import Ref
from interlock.sources import CompaniesHouse, Http
from interlock.sources.companies_house import display_name, predicate_for
from interlock.store import Store

OFFICER_SEARCH = {"items": [
    {"title": "PERSON-A, Example", "description": "Total number of appointments 2 - Born January 1970",
     "links": {"self": "/officers/OFF-A1/appointments"}},
    {"title": "PERSON-A, Other", "description": "Total number of appointments 1",
     "links": {"self": "/officers/OFF-A2/appointments"}},
]}
COMPANY_SEARCH = {"items": [
    {"title": "EXAMPLE HOLDINGS LTD", "company_number": "09000001", "company_status": "active",
     "description": "09000001 - Incorporated on 1 January 2010", "address_snippet": "1 Example Street"},
]}
APPOINTMENTS = {"total_results": 2, "items": [
    {"appointed_to": {"company_name": "EXAMPLE HOLDINGS LTD", "company_number": "09000001",
                      "company_status": "active"},
     "officer_role": "director", "appointed_on": "2015-03-01", "name": "PERSON-A, Example"},
    {"appointed_to": {"company_name": "SAMPLE ARTS TRADING LTD", "company_number": "09000002",
                      "company_status": "dissolved"},
     "officer_role": "secretary", "appointed_on": "2001-01-01", "resigned_on": "2009-12-31"},
]}
PROFILE = {"company_name": "EXAMPLE HOLDINGS LTD", "company_status": "active"}
COMPANY_OFFICERS = {"total_results": 2, "items": [
    {"name": "PERSON-B, Example", "officer_role": "director", "appointed_on": "2018-06-01",
     "links": {"officer": {"appointments": "/officers/OFF-B1/appointments"}}},
    {"name": "EXAMPLE NOMINEES LTD", "officer_role": "corporate-secretary", "appointed_on": "2010-01-01",
     "links": {"officer": {"appointments": "/officers/OFF-C1/appointments"}}},
]}
PSC = {"total_results": 3, "items": [
    {"kind": "individual-person-with-significant-control", "name": "Example Person-B",
     "natures_of_control": ["ownership-of-shares-75-to-100-percent"], "notified_on": "2018-06-01",
     "links": {"self": "/company/09000001/persons-with-significant-control/individual/PSC1"}},
    {"kind": "corporate-entity-person-with-significant-control", "name": "EXAMPLE PARENT PLC",
     "identification": {"registration_number": "123456", "place_registered": "Companies House",
                        "country_registered": "England"},
     "natures_of_control": ["voting-rights-25-to-50-percent"], "notified_on": "2016-04-06",
     "links": {"self": "/company/09000001/persons-with-significant-control/corporate-entity/PSC2"}},
    {"kind": "persons-with-significant-control-statement", "statement": "no-individual-or-entity",
     "links": {"self": "/company/09000001/persons-with-significant-control-statements/S1"}},
]}

ROUTES = {
    "/search/officers": OFFICER_SEARCH,
    "/search/companies": COMPANY_SEARCH,
    "/officers/OFF-A1/appointments": APPOINTMENTS,
    "/company/09000001": PROFILE,
    "/company/09000001/officers": COMPANY_OFFICERS,
    "/company/09000001/persons-with-significant-control": PSC,
}


def make(store=None, routes=ROUTES, seen=None, sleeps=None):
    def handler(req):
        if seen is not None:
            seen.append(req)
        data = routes.get(req.url.path)
        return httpx.Response(200, json=data) if data is not None else httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    http = Http(store, client=client, auth=("test-key", ""), min_interval=0.6,
                sleep=(sleeps.append if sleeps is not None else (lambda s: None)))
    return CompaniesHouse(http)


def test_names_and_roles():
    assert display_name("SMITH-JONES, Anna Maria") == "Anna Maria Smith-Jones"
    assert display_name("EXAMPLE HOLDINGS LTD") == "EXAMPLE HOLDINGS LTD"
    assert predicate_for("corporate-director") == "director_of"
    assert predicate_for("llp-designated-member") == "member_of"
    assert predicate_for("judicial-factor") == "judicial_factor_of"


def test_search_people_and_companies():
    cands = make().search("Person-A", type="person", hint="born 1970")
    assert [c.ref.value for c in cands][:2] == ["OFF-A1", "OFF-A2"]
    assert cands[0].ref.scheme == "ch-officer" and cands[0].ref.label == "Example Person-A"
    assert {c.ref.scheme for c in cands} == {"ch-officer"}  # people only

    both = make().search("Example", type="unknown")
    assert {c.ref.scheme for c in both} == {"ch-officer", "ch-company"}

    orgs = make().search("Example Holdings", type="org")
    assert [(c.ref.scheme, c.ref.value) for c in orgs] == [("ch-company", "09000001")]


def test_officer_appointments_include_past_roles():
    claims = make().links(Ref("ch-officer", "OFF-A1", "Example Person-A", "person"))
    assert [(c.predicate, c.object.value, c.start, c.end) for c in claims] == [
        ("director_of", "09000001", "2015-03-01", None),
        ("secretary_of", "09000002", "2001-01-01", "2009-12-31"),
    ]
    assert all(c.confidence == "high" and c.source == "companies-house" for c in claims)
    assert claims[0].url.endswith("/officers/OFF-A1/appointments")


def test_company_officers_and_psc():
    claims = make().links(Ref("ch-company", "09000001", "Example Holdings Ltd", "org"))
    got = {(c.subject.scheme, c.subject.value, c.predicate) for c in claims}
    assert got == {
        ("ch-officer", "OFF-B1", "director_of"),
        ("ch-officer", "OFF-C1", "secretary_of"),
        ("ch-psc", "09000001/PSC1", "has_significant_control_over"),
        ("ch-company", "00123456", "has_significant_control_over"),  # UK parent, padded number
    }
    by_subject = {c.subject.value: c for c in claims}
    assert by_subject["OFF-C1"].subject.type == "org"  # corporate secretary
    assert by_subject["09000001/PSC1"].quote == "ownership-of-shares-75-to-100-percent"
    assert by_subject["OFF-B1"].object.label == "EXAMPLE HOLDINGS LTD"


def test_missing_company_is_a_warning():
    ch = make()
    assert ch.links(Ref("ch-company", "99999999", "x", "org")) == []
    assert ch.warnings == ["company 99999999 not found"]


def test_key_sent_as_basic_auth_and_not_cached(tmp_path):
    seen = []
    store = Store(tmp_path / "p" / "interlock.db")
    make(store, seen=seen).links(Ref("ch-officer", "OFF-A1", "x", "person"))
    assert seen[0].headers["authorization"].startswith("Basic ")
    cached = " ".join(r[0] for r in store.db.execute("SELECT key || value FROM cache"))
    assert "test-key" not in cached and "dGVzdC1rZXk6" not in cached  # base64 of "test-key:"


def test_requests_are_spaced_out():
    sleeps = []
    make(sleeps=sleeps).links(Ref("ch-company", "09000001", "x", "org"))
    assert sleeps and all(0 < s <= 0.6 for s in sleeps)


def test_pagination():
    page1 = {"total_results": 3, "items": [APPOINTMENTS["items"][0]] * 2}
    page2 = {"total_results": 3, "items": [APPOINTMENTS["items"][1]]}

    def handler(req):
        start = int(req.url.params.get("start_index", 0))
        return httpx.Response(200, json=page1 if start == 0 else page2)

    ch = CompaniesHouse(Http(None, client=httpx.Client(transport=httpx.MockTransport(handler))))
    assert len(ch.links(Ref("ch-officer", "OFF-A1", "x", "person"))) == 3
