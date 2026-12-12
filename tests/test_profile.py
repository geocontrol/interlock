"""Profiles: missions and political descriptions from sources. Synthetic data only."""

from typer.testing import CliRunner

from interlock import paths
from interlock.cli import app
from interlock.model import Ref
from interlock.profile import Fact, described_as, fetch_profiles
from interlock.store import Store

ORG = Ref("wikidata", "Q9000201", "Example Policy Institute", "org")


def test_described_as_finds_terms_with_their_sentence():
    text = ("The Example Policy Institute is a centre-right, free market think tank. "
            "Its presidents were Person A (Conservative) and Person B (Labour). "
            "Founded in 1990, it counts several Conservative Party MPs among its members. "
            "It promotes green growth.")
    got = dict(described_as(text))
    assert "centre-right" in got and got["free-market"].startswith("The Example Policy Institute")
    assert "conservative" not in got  # a person's party, not the think tank's leaning
    assert "mentions the Conservative Party" in got
    assert "green" in got  # only with "green growth" and the like
    assert dict(described_as("A classical liberal institute."))  == {"classical liberal": "A classical liberal institute."}
    assert described_as("It works on greenhouse gases and the village green.") == []


def test_facts_refresh_cascade_and_merge(tmp_path):
    s = Store(tmp_path / "p" / "interlock.db")
    a = s.add_entity("Example Policy Institute", "org")
    b = s.add_entity("Example Policy Institute Ltd", "org")
    f = [Fact("description", "think tank on example policy", "Q1", "CC0-1.0")]
    s.set_facts(a, "wikidata", f + [Fact("alignment", "centre-right", "Q1/P1387/Q2", "CC0-1.0")])
    assert len(s.facts(a)) == 2
    s.set_facts(a, "wikidata", f)  # a refresh replaces, it doesn't append
    assert [r["kind"] for r in s.facts(a)] == ["description"]
    s.set_facts(b, "charity-commission", [Fact("activities", "Research and events", "1/overview", "OGL-3.0")])
    s.merge(a, b)
    assert {r["kind"] for r in s.facts(a)} == {"description", "activities"}
    s.remove_entity(a)
    assert s.facts() == []
    assert "profile" in {r["action"] for r in s.reviews()}
    s.close()


class FakeWikidata:
    name, schemes = "wikidata", ("wikidata",)

    def profiles(self, qids):
        return ({"Q9000201": [Fact("description", "example think tank", "Q9000201", "CC0-1.0"),
                              Fact("ideology", "example-ism", "Q9000201/P1142/Q3", "CC0-1.0")]},
                {"Q9000201": "Example Policy Institute"})


class FakeWikipedia:
    name, schemes = "wikipedia", ()

    def __init__(self):
        self.titles = []

    def profile(self, title):
        self.titles.append(title)
        return [Fact("summary", "The Example Policy Institute is a progressive think tank.", "enwiki:x", "CC-BY-SA-4.0"),
                Fact("described_as", "progressive", "enwiki:x", "CC-BY-SA-4.0",
                     quote="The Example Policy Institute is a progressive think tank.")]


class FakeCharity:
    name, schemes = "charity-commission", ("cc-charity",)

    def profile(self, value):
        return [Fact("activities", "Research, events and publications", f"{value}/overview", "OGL-3.0")]


def setup_project():
    assert CliRunner().invoke(app, ["project", "new", "pp"]).exit_code == 0
    s = Store(paths.db_path("pp"))
    eid = s.add_entity("Example Policy Institute", "org")
    s.confirm(eid, ORG, how="test")
    s.link_identifier(eid, Ref("cc-charity", "1900002", "Example Policy Institute", "org"), via="test")
    s.close()
    return eid


def test_fetch_profiles_uses_each_source(interlock_home):
    eid = setup_project()
    s = Store(paths.db_path("pp"))
    wp = FakeWikipedia()
    done, stored, warnings = fetch_profiles(
        s, {"wikidata": FakeWikidata(), "wikipedia": wp, "charity-commission": FakeCharity()}, s.entities())
    assert (done, stored, warnings) == (1, 5, [])
    assert wp.titles == ["Example Policy Institute"]  # title from Wikidata's sitelink, not a name search
    assert {(r["source"], r["kind"]) for r in s.facts(eid)} == {
        ("wikidata", "description"), ("wikidata", "ideology"), ("wikipedia", "summary"),
        ("wikipedia", "described_as"), ("charity-commission", "activities")}
    s.close()


def test_profile_command_and_app_view(interlock_home, monkeypatch):
    eid = setup_project()
    wp = FakeWikipedia()
    monkeypatch.setattr("interlock.cli.make_sources",
                        lambda store: {"wikidata": FakeWikidata(), "wikipedia": wp, "charity-commission": FakeCharity()})
    out = CliRunner().invoke(app, ["profile", "-p", "pp"])
    assert out.exit_code == 0, out.output
    assert "5 facts for 1 of 1" in out.output and "1 have a political description" in out.output
    from interlock.app import entity_detail, overview
    s = Store(paths.db_path("pp"))
    org = overview(s)["mine"][0]
    assert org["mission"] == {"text": "Research, events and publications", "source": "charity-commission", "kind": "activities"}
    assert [l["value"] for l in org["leaning"]] == ["example-ism", "progressive"]  # structured first
    assert len(entity_detail(s, eid)["facts"]) == 5
    s.close()


def test_user_tags_are_separate_audited_and_orgs_only(tmp_path):
    s = Store(tmp_path / "t" / "interlock.db")
    org = s.add_entity("Example Policy Institute", "org")
    other = s.add_entity("Example Policy Institute Ltd", "org")
    person = s.add_entity("Person A", "person")
    assert s.add_tag(org, "  Centre-Right ") and not s.add_tag(org, "centre-right")  # normalised, no duplicates
    import pytest
    with pytest.raises(ValueError):
        s.add_tag(person, "left")  # never a political label on a person
    with pytest.raises(ValueError):
        s.add_tag(org, "   ")
    s.add_tag(other, "check funding")
    s.merge(org, other)
    assert [t["tag"] for t in s.tags(org)] == ["centre-right", "check funding"]
    assert s.facts(org) == []  # tags are not source facts
    assert s.remove_tag(org, "check funding") and not s.remove_tag(org, "check funding")
    actions = [r["action"] for r in s.reviews()]
    assert actions.count("tag_added") == 2 and actions.count("tag_removed") == 1
    s.remove_entity(org)
    assert s.tags() == []
    s.close()


def test_tag_command_and_app(interlock_home):
    eid = setup_project()
    r = CliRunner()
    out = r.invoke(app, ["tag", str(eid), "centre-left", "-p", "pp"])
    assert out.exit_code == 0 and "centre-left (your tags)" in out.output
    from interlock.app import act, Jobs, entity_detail, overview
    act(Jobs(), "tag", {"project": "pp", "id": eid, "tag": "unclear"})
    s = Store(paths.db_path("pp"))
    assert overview(s)["mine"][0]["tags"] == ["centre-left", "unclear"]
    assert entity_detail(s, eid)["all_tags"] == ["centre-left", "unclear"]
    s.close()
    act(Jobs(), "tag", {"project": "pp", "id": eid, "tag": "unclear", "remove": True})
    assert "centre-left (your tags)" in r.invoke(app, ["tag", str(eid), "-p", "pp"]).output
