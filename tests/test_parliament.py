"""Parliament adapter against synthetic responses (no network). Every member is made up."""

import httpx
import pytest

from interlock.model import Ref
from interlock.sources import Http, Parliament
from interlock.sources.parliament import norm, parse_lords_interest


def fld(name, value):
    return {"name": name, "value": value}


MP = {"value": {"id": 9001, "nameDisplayAs": "Example Member", "latestParty": {"id": 77, "name": "Example Party"},
                "latestHouseMembership": {"house": 1, "membershipFrom": "Exampleton",
                                          "membershipStartDate": "2015-05-07T00:00:00"}}}
PEER = {"value": {"id": 9002, "nameDisplayAs": "Lord Example", "latestParty": {"id": 78, "name": "Crossbench"},
                  "latestHouseMembership": {"house": 2, "membershipStartDate": "2010-01-01T00:00:00"}}}
SEARCH = {"items": [MP, PEER]}
COMMONS = {"totalResults": 7, "items": [
    {"id": 1, "summary": "Columnist", "category": {"name": "Employment and earnings"},
     "fields": [fld("PayerName", "Example Media Group"), fld("PayerIsPrivateIndividual", False),
                fld("IsPaidAsDirectorOfPayer", False), fld("StartDate", "2020-01-01")]},
    {"id": 2, "parentInterestId": 1, "summary": "Ad hoc payment", "category": {"name": "Employment and earnings - Ad hoc payments"},
     "fields": [fld("Value", 500.0)]},
    {"id": 3, "summary": "Donation to office", "category": {"name": "Donations and other support (including loans) for activities as an MP"},
     "fields": [fld("DonorCompanyName", "Example Holdings Ltd"), fld("DonorStatus", "Company"),
                fld("DonorCompanyIdentifier", "9000001"), fld("DonorCompanyIdentifierSource", "Companies House"),
                fld("Value", 10000.0), fld("ReceivedDate", "2024-03-01")]},
    {"id": 4, "summary": "Tickets", "category": {"name": "Gifts, benefits and hospitality from UK sources"},
     "fields": [fld("DonorName", "Person C"), fld("DonorStatus", "Individual"), fld("Value", 250.0)]},
    {"id": 5, "summary": "Shares", "category": {"name": "Shareholdings"},
     "fields": [fld("OrganisationName", "Sample Arts Trading Ltd"), fld("ShareholdingThreshold", "over 15%")]},
    {"id": 6, "summary": "Sibling employed", "category": {"name": "Family members employed"},
     "fields": [fld("PersonName", "Private Person"), fld("JobTitle", "Assistant")]},
    {"id": 7, "summary": "Flat", "category": {"name": "Land and property (within or outside the UK)"},
     "fields": [fld("PropertyType", "Residential")]},
]}
LORDS = {"items": [
    {"value": {"member": {"id": 9002}, "interestCategories": [
        {"name": "Category 1: Remunerated employment etc.", "interests": [
            {"id": 501, "interest": "Director, Example Holdings Ltd (investment)", "createdWhen": "2019-02-01T00:00:00",
             "deletedWhen": None, "childInterests": [
                 {"id": 502, "interest": "Adviser to Example Bank", "createdWhen": "2019-02-01T00:00:00", "deletedWhen": None}]},
            {"id": 503, "interest": "Old role, Gone Ltd", "deletedWhen": "2020-01-01T00:00:00"}]},
        {"name": "Category 10: Non-financial interests (c)", "interests": [
            {"id": 504, "interest": "Trustee, Example Gallery Trust", "createdWhen": "2021-06-01T00:00:00", "deletedWhen": None},
            {"id": 505, "interest": "Recipient of a pension", "deletedWhen": None}]},
    ]}},
    {"value": {"member": {"id": 9999}, "interestCategories": [  # a namesake: must be ignored
        {"name": "Category 1", "interests": [{"id": 900, "interest": "Director, Namesake Ltd", "deletedWhen": None}]}]}},
]}


def world(req):
    path, params = req.url.path, req.url.params
    if path == "/api/Members/Search":
        return httpx.Response(200, json=SEARCH)
    if path == "/api/Members/9001":
        return httpx.Response(200, json=MP)
    if path == "/api/Members/9002":
        return httpx.Response(200, json=PEER)
    if path == "/api/v1/Interests":
        return httpx.Response(200, json=COMMONS if params["MemberId"] == "9001" else {"totalResults": 0, "items": []})
    if path == "/api/LordsInterests/Register":
        return httpx.Response(200, json=LORDS)
    return httpx.Response(404)


def make():
    return Parliament(Http(None, client=httpx.Client(transport=httpx.MockTransport(world)), sleep=lambda s: None))


def test_search_members():
    cands = make().search("Example", type="person", hint="Exampleton")
    assert cands[0].ref.value == "9001" and cands[0].ref.scheme == "parl-member"
    assert "Commons member" in cands[0].ref.description and "Example Party" in cands[0].ref.description
    assert make().search("Example", type="org") == []


def test_commons_register():
    claims = make().links(Ref("parl-member", "9001", "Example Member", "person"))
    got = {(c.subject.scheme, c.predicate, c.object.scheme, c.object.label if c.object.scheme != "parl-member" else "MP")
           for c in claims}
    assert got == {
        ("parl-member", "party_member_of", "parl-party", "Example Party"),
        ("parl-member", "paid_by", "parl-text", "Example Media Group"),
        ("ch-company", "donated_to", "parl-member", "MP"),       # linked by company number
        ("parl-text", "gave_gift_to", "parl-member", "MP"),
        ("parl-member", "shareholder_of", "parl-text", "Sample Arts Trading Ltd"),
    }
    donation = next(c for c in claims if c.predicate == "donated_to")
    assert donation.subject.value == "09000001"
    assert donation.quote == "Donation to office (£10,000)" and donation.start == "2024-03-01"
    gift = next(c for c in claims if c.predicate == "gave_gift_to")
    assert gift.subject.type == "person"
    assert all(c.licence.startswith("OPL-3.0") for c in claims)
    assert not any("Private Person" in (c.object.label + c.subject.label) for c in claims)  # family left out


def test_lords_register_parsed_low_confidence_and_namesakes_ignored():
    claims = make().links(Ref("parl-member", "9002", "Lord Example", "person"))
    lords = [c for c in claims if c.record_id.startswith("lords/")]
    assert sorted((c.predicate, c.object.label) for c in lords) == [
        ("adviser_to", "Example Bank"),
        ("director_of", "Example Holdings Ltd"),
        ("trustee_of", "Example Gallery Trust"),
    ]
    assert all(c.confidence == "low" and c.quote for c in lords)
    assert not any("Namesake" in c.object.label or "Gone" in c.object.label for c in claims)


def test_text_refs_are_per_member():
    p = make()
    a = p._text_ref(Ref("parl-member", "1", "A", "person"), "Example Ltd", "org")
    b = p._text_ref(Ref("parl-member", "2", "B", "person"), "EXAMPLE LIMITED", "org")
    assert a.value != b.value and a.value.endswith("/example")


@pytest.mark.parametrize("text,expected", [
    ("Director, Example Ltd (retail)", ("director_of", "Example Ltd")),
    ("Chair of the Board of Trustees, Example Gallery", ("chair_of", "Example Gallery")),
    ("Trustee of Example Trust", ("trustee_of", "Example Trust")),
    ("Shareholding in Example plc (property)", ("shareholder_of", "Example plc")),
    ("Recipient of a pension", None),
    ("Nil", None),
])
def test_parse_lords_interest(text, expected):
    assert parse_lords_interest(text, "Category 1") == expected


def test_money():
    from interlock.sources.parliament import money
    assert money(10000.0) == "£10,000" and money("1250.5") == "£1,250.50" and money("n/a") == "n/a"


def test_norm():
    assert norm("The Example Company Limited") == norm("EXAMPLE LTD") == "example"
