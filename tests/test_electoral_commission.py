"""Electoral Commission source against a synthetic export. Every donor is made up."""

import csv

import pytest
from typer.testing import CliRunner

from interlock import paths
from interlock.cli import app
from interlock.model import Ref
from interlock.sources import ElectoralCommission
from interlock.sources.electoral_commission import copy_minimised

COLUMNS = ["ECRef", "RegulatedEntityName", "RegulatedEntityType", "Value", "AcceptedDate",
           "AccountingUnitName", "DonorName", "AccountingUnitsAsCentralParty", "IsSponsorship",
           "DonorStatus", "RegulatedDoneeType", "CompanyRegistrationNumber", "Postcode",
           "DonationType", "NatureOfDonation", "PurposeOfVisit", "DonationAction", "ReceivedDate",
           "ReportedDate", "IsReportedPrePoll", "ReportingPeriodName", "IsBequest", "IsAggregation",
           "RegulatedEntityId", "AccountingUnitId", "DonorId", "CampaigningName", "RegisterName",
           "IsIrishSource"]


def row(ref, entity, eid, donor, did, status, value, date, company="", donee="", action="", etype="Political Party"):
    r = dict.fromkeys(COLUMNS, "")
    r.update(ECRef=ref, RegulatedEntityName=entity, RegulatedEntityId=eid, RegulatedEntityType=etype,
             DonorName=donor, DonorId=did, DonorStatus=status, Value=value, AcceptedDate=date,
             CompanyRegistrationNumber=company, RegulatedDoneeType=donee, DonationAction=action,
             Postcode="ZZ9 9ZZ", DonationType="Cash")
    return r


ROWS = [
    row("C0000001", "Example Party", "52", "Example Holdings Ltd", "1001", "Company", "£10,000.00", "01/02/2020", company="9000001"),
    row("C0000002", "Example Party", "52", "Example Holdings Ltd", "1001", "Company", "£5,000.00", "01/02/2022", company="9000001"),
    row("C0000003", "Example Party", "52", "Person A", "1002", "Individual", "£2,500.00", "15/06/2021"),
    row("C0000004", "Example Party", "52", "Person A", "1003", "Individual", "£1,000.00", "15/06/2023"),  # second ID, same name
    row("C0000005", "Example Member", "4001", "Person A", "1002", "Individual", "£750.00", "01/01/2024",
        donee="MP - Member of Parliament", etype="Regulated Donee"),
    row("C0000006", "Example Party", "52", "Returned Donor", "1004", "Individual", "£9,999.00", "01/01/2024", action="Returned"),
]


@pytest.fixture
def export(tmp_path):
    p = tmp_path / "results.csv"
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(ROWS)
    return p


@pytest.fixture
def ec(export, tmp_path):
    dest = tmp_path / "copy.csv"
    copy_minimised(export, dest)
    return ElectoralCommission(dest, top_donors=1)


def test_copy_drops_postcodes_and_checks_header(export, tmp_path):
    dest = tmp_path / "copy.csv"
    assert copy_minimised(export, dest) == 6
    text = dest.read_text()
    assert "Postcode" not in text and "ZZ9" not in text
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="missing columns"):
        copy_minimised(bad, tmp_path / "x.csv")


def test_search_donors_and_recipients(ec):
    cands = ec.search("Person A", type="person")
    assert sorted(c.ref.value for c in cands) == ["1002", "1003"]  # two donor IDs to pick from
    by = {c.ref.value: c for c in cands}
    assert "2 donations, £3,250, 2021–2024" in by["1002"].ref.description
    party = ec.search("Example Party")
    assert party[0].ref.scheme == "ec-entity" and party[0].ref.type == "org"
    member = ec.search("Example Member")[0].ref
    assert member.type == "person"


def test_donor_links_are_one_claim_per_recipient(ec):
    claims = ec.links(Ref("ec-donor", "1002", "Person A", "person"))
    got = sorted((c.object.label, c.start, c.end) for c in claims)
    assert got == [("Example Member", "2024-01-01", "2024-01-01"), ("Example Party", "2021-06-15", "2021-06-15")]
    assert all(c.predicate == "donated_to" and c.licence.startswith("Electoral Commission") for c in claims)


def test_company_number_and_aggregate(ec):
    (c,) = ec.links(Ref("ec-donor", "1001", "Example Holdings Ltd", "org"))
    assert c.quote.startswith("2 donations, £15,000, 2020–2022")
    assert c.extra["ecrefs"] == ["C0000001", "C0000002"]
    (same,) = ec.same_as(Ref("ec-donor", "1001", "x", "org"))
    assert (same.scheme, same.value) == ("ch-company", "09000001")


def test_party_keeps_largest_donors_and_drops_returned(ec):
    claims = ec.links(Ref("ec-entity", "52", "Example Party", "org"))
    assert [c.subject.value for c in claims] == ["1001"]  # top_donors=1 in this fixture
    assert ec.warnings == ["3 donors; kept the 1 largest by total value"]


def test_cli_dataset_and_multi_pick(export, interlock_home):
    r = CliRunner()
    out = r.invoke(app, ["dataset", "add", "electoral-commission", str(export)])
    assert out.exit_code == 0 and "6 rows" in out.output and "postcodes left out" in out.output
    assert paths.dataset_path("electoral-commission").exists()
    assert r.invoke(app, ["project", "new", "demo"]).exit_code == 0
    assert r.invoke(app, ["add", "Person A", "--type", "person"]).exit_code == 0
    out = r.invoke(app, ["resolve", "-s", "electoral-commission"], input="1,2\n")
    assert out.exit_code == 0, out.output
    assert out.output.count("Confirmed #1") == 2
    out = r.invoke(app, ["list"])
    assert "ec-donor:1002 ec-donor:1003" in out.output and "#2" not in out.output
    out = r.invoke(app, ["expand"])
    assert out.exit_code == 0 and out.output.count("links from electoral-commission") == 2  # both IDs followed
    out = r.invoke(app, ["dataset", "remove", "electoral-commission", "--yes"])
    assert out.exit_code == 0 and not paths.dataset_path("electoral-commission").exists()


def test_reserved_project_name(interlock_home):
    out = CliRunner().invoke(app, ["project", "new", "datasets"])
    assert out.exit_code == 1 and "reserved" in out.output
