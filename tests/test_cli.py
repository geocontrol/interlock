from typer.testing import CliRunner

from interlock.cli import app

runner = CliRunner()


def run(*args, input=None):
    result = runner.invoke(app, list(args), input=input)
    assert result.exit_code == 0, result.output
    return result.output


def setup_project():
    run("project", "new", "demo")
    run("add", "Person A", "--type", "person", "--hint", "trustee")
    run("add", "Person B", "--type", "person")


def test_full_flow(fake_source, interlock_home, tmp_path):
    setup_project()
    out = run("resolve", input="1\n1\n")
    assert "Confirmed #1 = wikidata:Q9000001" in out
    out = run("expand", "--depth", "2")
    assert "new claims" in out

    out = run("paths", "Person A", "Person B")
    assert "1 shortest path(s), 2 step(s)" in out
    assert "Example Holdings Ltd" in out

    out = run("paths", "Example Gallery Trust", "Sample Arts Foundation")
    assert "4 step(s)" in out

    out = run("boards")
    assert "Person A (2)" in out and "Person B (2)" in out

    out = run("export", str(tmp_path / "out"))
    assert "6 entities and 5 claims" in out
    assert (tmp_path / "out" / "claims.csv").read_text().count("\n") == 6
    attribution = (tmp_path / "out" / "ATTRIBUTION.txt").read_text()
    assert "wikidata: Includes data from Wikidata" in attribution
    assert "do not cover personal data" in attribution
    assert "parliament" not in attribution  # only sources actually used

    out = run("project", "delete", "demo", "--yes")
    assert "Deleted 'demo'" in out
    assert str((tmp_path / "out").resolve()) in out  # reminds about the export
    assert not (interlock_home / "demo").exists()


def test_resolve_can_say_none_or_skip(fake_source):
    setup_project()
    out = run("resolve", input="n\ns\n")
    assert "no match" in out and "Skipped" in out
    out = run("list")
    assert "no_match" in out and "pending" in out


def test_ambiguous_name_needs_a_number(fake_source):
    run("project", "new", "demo")
    run("add", "Person A")
    run("add", "Person A")
    result = runner.invoke(app, ["paths", "Person A", "Person B"])
    assert result.exit_code == 1
    assert "more than one entity" in result.output


def test_min_confidence_filters_paths(fake_source):
    setup_project()
    run("resolve", input="1\n1\n")
    run("expand", "--depth", "2")
    run("add", "Example Media Group", "--type", "org")
    out = run("paths", "Q9000002", "Q9000104")
    assert "2 step(s)" in out
    out = run("paths", "Q9000002", "Q9000104", "--min-confidence", "medium")
    assert "No path" in out


def test_rejecting_a_claim_breaks_the_path_and_is_logged(fake_source):
    setup_project()
    run("resolve", input="1\n1\n")
    run("expand")
    claims_out = run("claims", "Person B")
    cid = [line for line in claims_out.splitlines() if "board_member_of" in line][0].rsplit("#", 1)[1]
    run("claim", "reject", cid, "--reason", "test")
    assert "No path" in run("paths", "Person A", "Person B")
    assert "review_claim" in run("log")


def test_pick_option_non_interactive(fake_source):
    setup_project()
    out = run("resolve", "--pick", "1=Q9000009")
    assert "#1 Person A = wikidata:Q9000009" in out


def test_no_project_gives_clear_error():
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 1
    assert "No project selected" in result.output


def test_bad_project_name():
    result = runner.invoke(app, ["project", "new", "../escape"])
    assert result.exit_code == 1


def test_companies_house_without_key_explains(fake_source):
    run("project", "new", "demo")
    result = runner.invoke(app, ["resolve", "-s", "companies-house"])
    assert result.exit_code == 1
    assert "needs an API key" in result.output


def test_merge_is_confirmed_and_logged(fake_source):
    run("project", "new", "demo")
    run("add", "Person A")
    run("add", "A. Person")
    run("merge", "1", "2", "--yes", "--reason", "same register entry")
    assert "#2" not in run("list")
    assert "merge_confirmed" in run("log")


def test_same_as_links_ids_and_flags_duplicates(fake_source, monkeypatch):
    from fakes import HOLDINGS
    from interlock.model import Ref

    # Wikidata says Example Holdings has company number 09000001.
    fake_source.same_as = lambda ref: (
        [Ref("ch-company", "09000001", ref.label, "org")] if ref.value == HOLDINGS.value else [])
    run("project", "new", "demo")
    run("add", "Example Holdings Ltd", "--type", "org")
    run("add", "EXAMPLE HOLDINGS LTD", "--type", "org")
    run("resolve", "--pick", "1=Q9000102")
    from interlock import paths
    from interlock.store import Store
    s = Store(paths.db_path("demo"))
    s.confirm(2, Ref("ch-company", "09000001", "EXAMPLE HOLDINGS LTD", "org"))
    s.close()
    out = run("expand")
    assert "possible duplicate: #1" in out and "interlock merge 1 2" in out


def test_charity_commission_without_key_explains(fake_source):
    run("project", "new", "demo")
    result = runner.invoke(app, ["resolve", "-s", "charity-commission"])
    assert result.exit_code == 1
    assert "needs an API key" in result.output


def test_view_export_writes_one_file(tmp_path):
    from typer.testing import CliRunner
    from interlock.cli import app
    r = CliRunner()
    assert r.invoke(app, ["project", "new", "v"]).exit_code == 0
    assert r.invoke(app, ["add", "Person A"]).exit_code == 0
    out = tmp_path / "v.html"
    res = r.invoke(app, ["view", "--export", str(out)])
    assert res.exit_code == 0 and out.exists() and "personal data" in res.output
    assert "Person A" in out.read_text()


def test_cached_lookups_dont_count_towards_the_cap(fake_source):
    """A rerun walks through cached answers for free and carries on past them."""
    from types import SimpleNamespace
    from typer.testing import CliRunner
    from interlock.cli import app
    seen = set()
    fake_source.http = SimpleNamespace(requests=0)
    plain = fake_source.links

    def links(ref):  # a network request only the first time each ID is asked for
        if ref.value not in seen:
            seen.add(ref.value)
            fake_source.http.requests += 1
        return plain(ref)
    fake_source.links = links
    r = CliRunner()
    r.invoke(app, ["project", "new", "c"])
    r.invoke(app, ["add", "Person A"])
    r.invoke(app, ["resolve", "--pick", "1=Q9000001"])
    first = r.invoke(app, ["expand", "--depth", "2", "--max-lookups", "2"])
    assert "Stopped at 2 lookups" in first.output
    second = r.invoke(app, ["expand", "--depth", "2", "--max-lookups", "2"])
    assert "answered from the cache" in second.output or "Stopped" in second.output
    assert len(seen) > 2  # the second run got further than the first


def test_expand_all_starts_from_every_entity(fake_source):
    from typer.testing import CliRunner
    from interlock.cli import app
    r = CliRunner()
    r.invoke(app, ["project", "new", "all"])
    r.invoke(app, ["add", "Person A"])
    r.invoke(app, ["resolve", "--pick", "1=Q9000001"])
    r.invoke(app, ["expand"])
    before = len(fake_source.lookups)
    out = r.invoke(app, ["expand", "--all"])
    assert out.exit_code == 0
    assert len(fake_source.lookups) - before > 1  # found entities were looked up too
