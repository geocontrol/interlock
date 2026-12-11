"""suggest: same-name matches against Parliament and the donations register. Synthetic data."""

from typer.testing import CliRunner

from interlock import paths
from interlock.cli import app
from interlock.model import Candidate, FoundClaim, Ref
from interlock.sources.base import SourceError
from interlock.store import Store
from test_electoral_commission import export  # noqa: F401  (fixture)


class FakeParliament:
    name, schemes, licence = "parliament", ("parl-member", "parl-party", "parl-text"), "OPL-3.0"

    def __init__(self, fail_for=()):
        self.queries = []
        self.fail_for = fail_for

    def search(self, name, type="unknown", hint=None):
        self.queries.append(name)
        if name in self.fail_for:
            raise SourceError("down")
        members = {
            "person a": [Ref("parl-member", "9001", "Person A", "person", "Commons member"),
                         Ref("parl-member", "9002", "Person Abbott", "person", "Commons member")],
            "person b": [Ref("parl-member", "9003", "Lord B of Example", "person", "Lords member")],
            "person c": [Ref("parl-member", "9004", "Lord D of Example", "person", "Lords member")],
        }
        return [Candidate(r, 1.0) for r in members.get(name, [])]

    def links(self, ref):
        return []


def setup(monkeypatch, parl):
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"parliament": parl})
    r = CliRunner()
    assert r.invoke(app, ["project", "new", "sg"]).exit_code == 0
    s = Store(paths.db_path("sg"))
    trustee, b, c = (Ref("cc-trustee", "T1", "Person Maria A", "person"),
                     Ref("ch-officer", "O2", "Person B", "person"),
                     Ref("ch-officer", "O3", "Person C", "person"))
    org = Ref("cc-charity", "1900001", "Example Gallery Trust", "org")
    s.add_claims([FoundClaim(subject=p, predicate="trustee_of", object=org, source="charity-commission",
                             record_id=f"r{i}", licence="OGL-3.0", url="") for i, p in enumerate((trustee, b, c))])
    s.close()
    return r


def test_lists_suggestions_without_changing_anything(monkeypatch, interlock_home):
    parl = FakeParliament()
    r = setup(monkeypatch, parl)
    out = r.invoke(app, ["suggest"])
    assert out.exit_code == 0, out.output
    assert "person a" in parl.queries  # middle name dropped
    assert "Person A (parl-member:9001)" in out.output and "same first and last name" in out.output
    assert "9002" not in out.output  # different surname
    assert "Lord B of Example (parl-member:9003)" in out.output and "check the first names" in out.output
    assert "9004" not in out.output  # a peer with another surname
    assert "2 people to check (2 possible IDs)" in out.output
    s = Store(paths.db_path("sg"))
    assert all(sc != "parl-member" for e in s.entities() for sc, _ in s.identifiers(e["id"]))


def test_review_confirms_and_remembers_rejections(monkeypatch, interlock_home):
    r = setup(monkeypatch, FakeParliament())
    out = r.invoke(app, ["suggest", "--review"], input="1\nn\n")
    assert out.exit_code == 0, out.output
    assert "1 confirmed, 1 rejected" in out.output
    s = Store(paths.db_path("sg"))
    person_a = next(e for e in s.entities() if e["name"] == "Person Maria A")
    assert ("parl-member", "9001") in s.identifiers(person_a["id"])
    assert any(rv["action"] == "suggestion_rejected" for rv in s.reviews())
    s.close()
    again = r.invoke(app, ["suggest"])
    assert "No suggestions." in again.output  # one now linked, the other rejected


def test_failed_lookups_are_counted(monkeypatch, interlock_home):
    r = setup(monkeypatch, FakeParliament(fail_for=("person b",)))
    out = r.invoke(app, ["suggest"])
    assert "1 lookups failed" in out.output and "1 people to check" in out.output


def test_donations_register_suggestions(export, interlock_home):
    r = CliRunner()
    r.invoke(app, ["dataset", "add", "electoral-commission", str(export)])
    r.invoke(app, ["project", "new", "don"])
    s = Store(paths.db_path("don"))
    s.add_claims([FoundClaim(subject=Ref("ch-officer", "O1", "Person A", "person"), predicate="director_of",
                             object=Ref("ch-company", "09000001", "Example Holdings Ltd", "org"),
                             source="companies-house", record_id="r", licence="x", url="")])
    s.close()
    out = r.invoke(app, ["suggest", "-s", "electoral-commission"])
    assert out.exit_code == 0, out.output
    assert "ec-donor:1002" in out.output and "ec-donor:1003" in out.output
    assert "1 people to check (2 possible IDs)" in out.output  # one person, two donor IDs
    assert "ec-donor:1001" not in out.output  # the company donor isn't a person


def test_only_known_sources(interlock_home):
    r = CliRunner()
    r.invoke(app, ["project", "new", "x"])
    out = r.invoke(app, ["suggest", "-s", "wikidata"])
    assert out.exit_code == 1 and "parliament or electoral-commission" in out.output


def test_review_picks_several_ids_for_one_person(export, interlock_home):
    r = CliRunner()
    r.invoke(app, ["dataset", "add", "electoral-commission", str(export)])
    r.invoke(app, ["project", "new", "multi"])
    s = Store(paths.db_path("multi"))
    s.add_claims([FoundClaim(subject=Ref("ch-officer", "O1", "Person A", "person"), predicate="director_of",
                             object=Ref("ch-company", "09000001", "Example Holdings Ltd", "org"),
                             source="companies-house", record_id="r", licence="x", url="")])
    s.close()
    out = r.invoke(app, ["suggest", "--review", "-s", "electoral-commission"], input="1,2\n")
    assert "2 confirmed, 0 rejected" in out.output, out.output
    s = Store(paths.db_path("multi"))
    pa = next(e for e in s.entities() if e["name"] == "Person A")
    assert {v for sc, v in s.identifiers(pa["id"]) if sc == "ec-donor"} == {"1002", "1003"}
