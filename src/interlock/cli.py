"""Command-line interface: `interlock --help`."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

import typer

from . import paths
from .export import export_csv
from .graph import (name_key, possible_controlling_bodies, possible_duplicates, possible_org_duplicates,
                    shared_boards, shortest_paths)
from .model import ENTITY_TYPES, Ref
from . import config
from .sources import (CharityCommission, CompaniesHouse, ElectoralCommission, Http, Parliament,
                      SourceError, Wikidata)
from .sources.electoral_commission import copy_minimised
from .sources.charity_commission import MIN_INTERVAL as CC_INTERVAL
from .sources.companies_house import MIN_INTERVAL as CH_INTERVAL
from .sources.parliament import MIN_INTERVAL as PARL_INTERVAL
from .store import Store

app = typer.Typer(help="Find people and organisations and show how they connect.",
                  no_args_is_help=True)
project_app = typer.Typer(help="Create, switch and delete projects.", no_args_is_help=True)
claim_app = typer.Typer(help="Confirm or reject individual claims.", no_args_is_help=True)
dataset_app = typer.Typer(help="Add, list and remove datasets you've downloaded (shared by all projects).",
                          no_args_is_help=True)
app.add_typer(dataset_app, name="dataset")
app.add_typer(project_app, name="project")
app.add_typer(claim_app, name="claim")

ProjectOpt = typer.Option(None, "--project", "-p", help="Project name (default: current).")


def make_sources(store: Store) -> dict:
    """Source adapters keyed by name. Sources needing a key are left out without one.
    Tests replace this."""
    sources = {"wikidata": Wikidata(Http(store)),
               "parliament": Parliament(Http(store, min_interval=PARL_INTERVAL))}
    ch_key = config.key("companies-house")
    if ch_key:
        sources["companies-house"] = CompaniesHouse(
            Http(store, auth=(ch_key, ""), min_interval=CH_INTERVAL))
    ec = paths.dataset_path("electoral-commission")
    if ec.exists():
        sources["electoral-commission"] = ElectoralCommission(ec)
    cc_key = config.key("charity-commission-primary")
    if cc_key:
        sources["charity-commission"] = CharityCommission(
            Http(store, headers={"Ocp-Apim-Subscription-Key": cc_key}, min_interval=CC_INTERVAL))
    return sources


def profile_sources(store: Store) -> dict:
    """Sources for `profile`: the usual ones plus Wikipedia (organisation summaries only)."""
    from .sources.wikipedia import Wikipedia
    sources = make_sources(store)
    sources.setdefault("wikipedia", Wikipedia(Http(store, min_interval=0.2)))
    return sources


def by_scheme(sources: dict) -> dict[str, list]:
    """Sources to ask about each identifier scheme: the source that owns it, plus any
    that follow it (the donations register follows company numbers)."""
    out: dict[str, list] = {}
    for src in sources.values():
        for scheme in src.schemes:
            out.setdefault(scheme, []).insert(0, src)
        for scheme in getattr(src, "follows", ()):
            out.setdefault(scheme, []).append(src)
    return out


def get_source(sources: dict, name: str):
    src = sources.get(name)
    if src is None:
        if name == "companies-house":
            fail("Companies House needs an API key: add `companies-house: <key>` to "
                 f"{config.path()} or set INTERLOCK_COMPANIES_HOUSE_KEY.")
        if name == "electoral-commission":
            fail("The Electoral Commission source uses an export you download: run "
                 "`interlock dataset add electoral-commission <results.csv>` first.")
        if name == "charity-commission":
            fail("The Charity Commission needs an API key: add `charity-commission-primary: <key>` "
                 f"to {config.path()} or set INTERLOCK_CHARITY_COMMISSION_KEY.")
        fail(f"Unknown source '{name}'. Available: {', '.join(sources)}.")
    return src


def fail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(1)


def open_store(project: str | None) -> Store:
    name = project or paths.get_current()
    if not name:
        fail("No project selected. Run `interlock project new <name>` first.")
    try:
        db = paths.db_path(name)
    except ValueError as e:
        fail(str(e))
    if not db.exists():
        fail(f"No project called '{name}'. See `interlock project list`.")
    return Store(db)


def pick_entity(store: Store, text: str):
    rows = store.find_entities(text)
    if not rows:
        fail(f"Nothing matches '{text}'. Use a name, a source ID (like Q42) or an entity number.")
    if len(rows) > 1:
        listing = ", ".join(f"#{r['id']} {r['name']}" for r in rows)
        fail(f"'{text}' matches more than one entity ({listing}). Use the number.")
    return rows[0]


def describe_claim(c) -> str:
    when = ""
    if c["start"] or c["end"]:
        when = f" [{c['start'] or '?'} to {c['end'] or 'now'}]"
    review = "" if c["review"] == "machine" else f" ({c['review']})"
    return (f"{c['subject_name']} --{c['predicate']}--> {c['object_name']}{when}"
            f"  · {c['source']} {c['record_id']} · {c['confidence']}{review} · #{c['id']}")


# ---- projects ---------------------------------------------------------

@project_app.command("new")
def project_new(name: str):
    """Create a project and make it current."""
    try:
        db = paths.db_path(name)
    except ValueError as e:
        fail(str(e))
    if db.exists():
        fail(f"Project '{name}' already exists.")
    Store(db).close()
    paths.set_current(name)
    typer.echo(f"Created project '{name}' in {db.parent}")


@project_app.command("use")
def project_use(name: str):
    """Make an existing project current."""
    if not paths.db_path(name).exists():
        fail(f"No project called '{name}'.")
    paths.set_current(name)
    typer.echo(f"Now using '{name}'.")


@project_app.command("list")
def project_list():
    """List projects."""
    home = paths.home()
    current = paths.get_current()
    names = sorted(p.parent.name for p in home.glob("*/interlock.db")) if home.exists() else []
    if not names:
        typer.echo("No projects yet.")
    for n in names:
        typer.echo(f"{'*' if n == current else ' '} {n}")


@project_app.command("status")
def project_status(project: Optional[str] = ProjectOpt):
    """Counts for the current project."""
    store = open_store(project)
    for k, v in store.counts().items():
        typer.echo(f"{k:12} {v}")
    by_status = {}
    for e in store.entities():
        by_status[e["status"]] = by_status.get(e["status"], 0) + 1
    typer.echo("entity status " + ", ".join(f"{k} {v}" for k, v in sorted(by_status.items())))


@project_app.command("delete")
def project_delete(name: str, yes: bool = typer.Option(False, "--yes", help="Don't ask.")):
    """Delete a project and everything derived from it (rule 1.1)."""
    try:
        d = paths.project_dir(name)
    except ValueError as e:
        fail(str(e))
    if not (d / "interlock.db").exists():
        fail(f"No project called '{name}'.")
    store = Store(d / "interlock.db")
    counts, exports = store.counts(), store.exports()
    store.close()
    summary = ", ".join(f"{v} {k}" for k, v in counts.items())
    if not yes and not typer.confirm(f"Delete '{name}' ({summary})? This can't be undone."):
        raise typer.Exit(1)
    shutil.rmtree(d)
    if paths.get_current() == name:
        paths.set_current(None)
    typer.echo(f"Deleted '{name}': {summary}.")
    if exports:
        typer.secho("Exports written outside the project still exist; delete them yourself:",
                    fg=typer.colors.YELLOW)
        for p in exports:
            typer.echo(f"  {p}")


# ---- datasets ---------------------------------------------------------

@dataset_app.command("add")
def dataset_add(name: str = typer.Argument(..., help="electoral-commission"),
                file: Path = typer.Argument(..., exists=True, dir_okay=False, help="The export you downloaded.")):
    """Keep a local copy of an export (columns Interlock doesn't need are left out)."""
    try:
        dest = paths.dataset_path(name)
    except ValueError as e:
        fail(str(e))
    tmp = dest.with_suffix(".tmp")
    try:
        rows = copy_minimised(file, tmp)
    except ValueError as e:
        tmp.unlink(missing_ok=True)
        fail(str(e))
    tmp.replace(dest)
    typer.echo(f"Added {name}: {rows:,} rows, stored at {dest} (postcodes left out).")
    typer.echo(f"Your original file is untouched: delete {file} yourself if you no longer need it.")


@dataset_app.command("list")
def dataset_list():
    """Datasets added so far."""
    any_found = False
    for name in paths.DATASETS:
        p = paths.dataset_path(name)
        if p.exists():
            any_found = True
            from datetime import datetime
            when = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            typer.echo(f"{name}: {p} (added {when})")
    if not any_found:
        typer.echo("No datasets yet.")


@dataset_app.command("remove")
def dataset_remove(name: str, yes: bool = typer.Option(False, "--yes", help="Don't ask.")):
    """Delete a dataset's local copy. Claims already in projects stay until you delete them."""
    try:
        p = paths.dataset_path(name)
    except ValueError as e:
        fail(str(e))
    if not p.exists():
        fail(f"No {name} dataset.")
    if not yes and not typer.confirm(f"Delete {p}?"):
        raise typer.Exit(1)
    shutil.rmtree(p.parent)
    typer.echo(f"Deleted the {name} dataset.")


# ---- entities ---------------------------------------------------------

@app.command()
def add(names: list[str] = typer.Argument(..., help="One or more names."),
        type: str = typer.Option("unknown", "--type", "-t", help="person, org or unknown"),
        hint: Optional[str] = typer.Option(None, "--hint", help="Words that help matching, e.g. 'museum trustee'"),
        project: Optional[str] = ProjectOpt):
    """Add people or organisations to look up."""
    if type not in ENTITY_TYPES:
        fail(f"--type must be one of {', '.join(ENTITY_TYPES)}")
    store = open_store(project)
    for n in names:
        eid = store.add_entity(n, type, hint)
        typer.echo(f"#{eid} {n}")


@app.command("list")
def list_entities(status: Optional[str] = typer.Option(None, help="pending, confirmed, identified, no_match"),
                  project: Optional[str] = ProjectOpt):
    """List entities."""
    store = open_store(project)
    for e in store.entities(status):
        ids = store.id_text(e["id"])
        typer.echo(f"#{e['id']:<5} {e['name']:<40} {e['type']:<8} {e['status']:<10} {ids}")


@app.command()
def resolve(pick: list[str] = typer.Option([], "--pick", help="Non-interactive: ENTITY=ID, e.g. 3=Q42"),
            source: str = typer.Option("wikidata", "--source", "-s",
                                       help="wikidata, companies-house, charity-commission, parliament or electoral-commission"),
            entity: list[str] = typer.Option([], "--entity", "-e",
                                             help="Only these entities (name, ID or number)."),
            project: Optional[str] = ProjectOpt):
    """Match names to a source's IDs. You confirm every match.

    With wikidata (the default), works through entities still pending. With another
    source, works through the entities you added that have no ID from it yet.
    """
    store = open_store(project)
    src = get_source(make_sources(store), source)

    if pick:
        for p in pick:
            ent_text, _, value = p.partition("=")
            if not value:
                fail(f"--pick needs ENTITY=ID, got '{p}'")
            ent = pick_entity(store, ent_text)
            cands = {c["value"]: c for c in store.candidates(ent["id"])}
            c = cands.get(value)
            if c is None and len(src.schemes) > 1:
                fail(f"Run `interlock resolve -s {source} -e {ent['id']}` first, so the "
                     f"ID type is known, or pick it interactively.")
            scheme = c["scheme"] if c else src.schemes[0]
            ref = Ref(scheme, value, c["label"] if c else value, c["type"] if c else "unknown",
                      c["description"] if c else "")
            eid = store.confirm(ent["id"], ref, how="pick-option")
            typer.echo(f"#{eid} {ent['name']} = {scheme}:{value}")
        return

    if entity:
        todo = [pick_entity(store, e) for e in entity]
    elif source == "wikidata":
        todo = store.entities("pending")
    else:
        todo = [e for e in store.entities()
                if e["added_by"] == "user" and e["status"] in ("pending", "confirmed")
                and not {sc for sc, _ in store.identifiers(e["id"])} & set(src.schemes)]
    if not todo:
        typer.echo("Nothing waiting to be matched.")
        return
    for ent in todo:
        try:
            cands = src.search(ent["name"], ent["type"], ent["hint"])
            # Registers often hold "Anna Smith" where another holds "Anna Maria Smith Dame":
            # if a person's full name finds nothing, try first and last name only.
            short = name_key(ent["name"]) if ent["type"] != "org" else None
            note = ""
            if not cands and short and " ".join(short) != ent["name"].lower():
                cands = src.search(" ".join(short), ent["type"], ent["hint"])
                if cands:
                    note = f"  (nothing under the full name; searched as “{' '.join(short).title()}”)"
        except SourceError as e:
            fail(str(e))
        store.set_candidates(ent["id"], cands)
        typer.secho(f"\n#{ent['id']} {ent['name']}" + (f"  (hint: {ent['hint']})" if ent["hint"] else ""),
                    bold=True)
        if note:
            typer.echo(note)
        if not cands:
            typer.echo("  No candidates found.")
            continue
        rows = store.candidates(ent["id"])
        for i, c in enumerate(rows, 1):
            typer.echo(f"  {i}. {c['label']} ({c['scheme']}:{c['value']}, {c['type']}): "
                       f"{c['description'] or 'no description'}")
        answer = typer.prompt("  Pick a number (or several that are the same, e.g. 1,3), "
                              "s to skip, n for none of these, q to stop",
                              default="s").strip().lower()
        if answer == "q":
            break
        picks = [a.strip() for a in answer.split(",")]
        if answer == "n":
            if source == "wikidata":
                store.mark_no_match(ent["id"])
            typer.echo("  Marked: no match." if source == "wikidata" else "  None of these.")
        elif picks and all(a.isdigit() and 1 <= int(a) <= len(rows) for a in picks):
            eid = ent["id"]
            chosen = [rows[int(a) - 1] for a in dict.fromkeys(picks)]
            for c in chosen:
                ref = Ref(c["scheme"], c["value"], c["label"], c["type"], c["description"] or "")
                eid = store.confirm(eid, ref, how="interactive" if len(chosen) == 1 else "interactive-multi")
                typer.echo(f"  Confirmed #{eid} = {c['scheme']}:{c['value']}")
        else:
            typer.echo("  Skipped.")


@app.command()
def merge(keep: str = typer.Argument(..., help="Entity to keep (name, ID or number)."),
          drop: str = typer.Argument(..., help="Entity to fold into it."),
          reason: Optional[str] = typer.Option(None, help="Why you're sure they're the same."),
          yes: bool = typer.Option(False, "--yes", help="Don't ask."),
          project: Optional[str] = ProjectOpt):
    """Confirm two entities are the same and merge them. Recorded in the log."""
    store = open_store(project)
    a, b = pick_entity(store, keep), pick_entity(store, drop)
    if a["id"] == b["id"]:
        fail("Those are the same entity already.")
    ids_a = store.id_text(a["id"], ", ") or "no IDs"
    ids_b = store.id_text(b["id"], ", ") or "no IDs"
    if not yes and not typer.confirm(
            f"Merge #{b['id']} {b['name']} ({ids_b}) into #{a['id']} {a['name']} ({ids_a})?"):
        raise typer.Exit(1)
    store.merge(a["id"], b["id"], reason)
    typer.echo(f"Merged #{b['id']} into #{a['id']}.")


@app.command()
def expand(depth: int = typer.Option(1, min=1, max=3, help="How many steps out to follow."),
           max_lookups: int = typer.Option(50, help="Stop after this many lookups that go to an online "
                                                 "source (cached answers and local datasets don't count)."),
           only: Optional[str] = typer.Option(None, "--source", "-s", help="Only this source."),
           everyone: bool = typer.Option(False, "--all", help="Start from every entity in the project, "
                                         "not just the ones you confirmed. Best with -s, e.g. "
                                         "`expand --all -s electoral-commission`."),
           project: Optional[str] = ProjectOpt):
    """Fetch known links for confirmed entities from each source."""
    store = open_store(project)
    sources = make_sources(store)
    if only:
        sources = {only: get_source(sources, only)}
    schemes = by_scheme(sources)
    frontier = [e["id"] for e in (store.entities() if everyone else store.entities("confirmed"))]
    done: set[tuple[int, str, str, str]] = set()
    lookups = cached = 0

    def network() -> int:
        return sum(getattr(getattr(src, "http", None), "requests", 0) for src in sources.values())
    for level in range(1, depth + 1):
        found_ids: list[int] = []
        for eid in frontier:
            ent = store.entity(eid)
            if ent is None:
                continue
            # Identifiers can grow while we work (Wikidata may give a company number),
            # so keep going until every identifier of this entity has been looked up.
            while True:
                todo = [(s, v, src) for s, v in store.identifiers(eid) for src in schemes.get(s, [])
                        if (eid, s, v, src.name) not in done]
                if not todo:
                    break
                for scheme, value, src in todo:
                    done.add((eid, scheme, value, src.name))
                    if lookups >= max_lookups:
                        typer.secho(f"Stopped at {max_lookups} lookups; run again or raise "
                                    "--max-lookups.", fg=typer.colors.YELLOW)
                        return
                    ref = Ref(scheme, value, ent["name"], ent["type"])
                    before = network()
                    try:
                        found = src.links(ref)
                    except SourceError as e:
                        typer.secho(f"  {ent['name']}: {e}", fg=typer.colors.YELLOW)
                        continue
                    finally:
                        # Only requests to online services count towards the cap. Answers from
                        # the cache or a local dataset are free, so a rerun carries on where
                        # the last one stopped.
                        if network() > before:
                            lookups += 1
                        else:
                            cached += 1
                    for w in getattr(src, "warnings", []):
                        typer.secho(f"  warning: {w}", fg=typer.colors.YELLOW)
                    new_c, new_e = store.add_claims(found)
                    typer.echo(f"  [{level}] {ent['name']}: {len(found)} links from {src.name}"
                               f" ({new_c} new claims, {new_e} new entities)")
                    if hasattr(src, "same_as"):
                        try:
                            others = src.same_as(ref)
                        except SourceError:
                            others = []
                        for other in others:
                            dup = store.link_identifier(eid, other, via=f"{scheme}:{value}")
                            if dup is not None:
                                d = store.entity(dup)
                                typer.secho(
                                    f"  possible duplicate: #{eid} {ent['name']} and #{dup} "
                                    f"{d['name']} share {other.scheme}:{other.value}. If they're "
                                    f"the same, run `interlock merge {eid} {dup}`.",
                                    fg=typer.colors.YELLOW)
                    for f in found:
                        for r in (f.subject, f.object):
                            rid = store.entity_for_ref(r)
                            if rid is not None and rid != eid:
                                found_ids.append(rid)
        frontier = list(dict.fromkeys(found_ids))
    typer.echo(f"Done: {lookups} lookups" + (f", plus {cached} answered from the cache or a local dataset." if cached else "."))


# ---- questions ---------------------------------------------------------

@app.command("paths")
def paths_cmd(a: str, b: str,
              max_paths: int = typer.Option(5, help="Most paths to show."),
              min_confidence: str = typer.Option("low", help="low, medium or high"),
              project: Optional[str] = ProjectOpt):
    """Who links A and B? Shortest paths, with the evidence for each step."""
    store = open_store(project)
    ea, eb = pick_entity(store, a), pick_entity(store, b)
    found = shortest_paths(store, ea["id"], eb["id"], max_paths, min_confidence=min_confidence)
    if not found:
        typer.echo(f"No path between {ea['name']} and {eb['name']} in this project yet. Try `expand --depth 2`.")
        return
    typer.echo(f"{len(found)} shortest path(s), {len(found[0])} step(s):")
    for i, path in enumerate(found, 1):
        typer.secho(f"\nPath {i}", bold=True)
        for c in path:
            typer.echo(f"  {describe_claim(c)}")
            if c["url"]:
                typer.echo(f"      {c['url']}")


@app.command()
def boards(min_orgs: int = typer.Option(2, help="Least number of organisations."),
           current: bool = typer.Option(False, "--current", help="Only seats with no end date."),
           include_orgs: bool = typer.Option(False, "--include-orgs",
                                             help="Also list companies that act as directors."),
           project: Optional[str] = ProjectOpt):
    """People with board or leadership roles at several organisations."""
    store = open_store(project)
    rows = shared_boards(store, min_orgs, people_only=not include_orgs, current=current)
    if not rows:
        typer.echo("No one found with that many board or leadership roles.")
    for person, orgs in rows:
        typer.echo(f"{person['name']} ({len(orgs)}): " + "; ".join(orgs))


@app.command()
def duplicates(project: Optional[str] = ProjectOpt):
    """Suggest people who may be the same: same name (titles removed), linked to the same
    organisation. Nothing is merged: check each one, then run `interlock merge`."""
    store = open_store(project)
    rows = possible_duplicates(store)
    orgs = possible_org_duplicates(store)
    bodies = possible_controlling_bodies(store)
    if not rows and not orgs and not bodies:
        typer.echo("No likely duplicates found.")
        return
    for a, b in orgs:
        ids_a = store.id_text(a["id"], ", ")
        ids_b = store.id_text(b["id"], ", ")
        typer.echo(f"#{a['id']} {a['name']} ({ids_a})  ~  #{b['id']} {b['name']} ({ids_b})")
        typer.echo("    same organisation name; one was named in free text with no ID")
        typer.echo(f"    if they're the same: interlock merge {a['id']} {b['id']}")
    for a, b in bodies:
        ids_a = store.id_text(a["id"], ", ")
        ids_b = store.id_text(b["id"], ", ") or "no IDs"
        typer.echo(f"#{a['id']} {a['name']} ({ids_a})  ~  #{b['id']} {b['name']} ({ids_b})")
        typer.echo("    a controlling body in Companies House whose name contains the other's: "
                   "often the same organisation")
        typer.echo(f"    if they're the same: interlock merge {b['id']} {a['id']}")
    for a, b, shared in rows:
        ids_a = store.id_text(a["id"], ", ")
        ids_b = store.id_text(b["id"], ", ")
        typer.echo(f"#{a['id']} {a['name']} ({ids_a})  ~  #{b['id']} {b['name']} ({ids_b})")
        typer.echo(f"    both linked to: {'; '.join(shared[:3])}" + (" ..." if len(shared) > 3 else ""))
        typer.echo(f"    if they're the same: interlock merge {a['id']} {b['id']}")


@app.command()
def claims(entity: Optional[str] = typer.Argument(None, help="Only claims touching this entity."),
           rejected: bool = typer.Option(False, help="Include rejected claims."),
           project: Optional[str] = ProjectOpt):
    """List claims with their sources."""
    store = open_store(project)
    eid = pick_entity(store, entity)["id"] if entity else None
    for c in store.claims(include_rejected=rejected):
        if eid is None or eid in (c["subject_id"], c["object_id"]):
            typer.echo(describe_claim(c))


@claim_app.command("confirm")
def claim_confirm(claim_id: int, reason: Optional[str] = typer.Option(None),
                  project: Optional[str] = ProjectOpt):
    """Mark a claim as checked by a person."""
    _review(project, claim_id, "confirmed", reason)


@claim_app.command("reject")
def claim_reject(claim_id: int, reason: Optional[str] = typer.Option(None),
                 project: Optional[str] = ProjectOpt):
    """Mark a claim as wrong. Rejected claims are hidden and left out of paths."""
    _review(project, claim_id, "rejected", reason)


def _review(project, claim_id, state, reason):
    store = open_store(project)
    try:
        store.set_claim_review(claim_id, state, reason)
    except KeyError:
        fail(f"No claim #{claim_id}.")
    typer.echo(f"Claim #{claim_id}: {state}.")


@app.command()
def view(port: int = typer.Option(0, help="Port to listen on (default: any free port)."),
         no_open: bool = typer.Option(False, "--no-open", help="Don't open a browser."),
         export: Optional[Path] = typer.Option(None, "--export",
                                               help="Write one self-contained HTML file instead of serving."),
         project: Optional[str] = ProjectOpt):
    """Explore the graph in your browser: filters, evidence for each link, and paths."""
    from .viewer import export_html, serve
    store = open_store(project)
    if export:
        counts = export_html(store, export)
        store.close()
        typer.echo(f"Wrote {export} ({counts['entities']} entities, {counts['claims']} links). It holds "
                   "real people's names and roles: personal data and research working material. "
                   "Keep it on your machine; don't publish or post it.")
        return
    db = store.path
    store.close()
    serve(db, port=port, open_browser=not no_open, echo=typer.echo)


@app.command()
def profile(entity: Optional[list[str]] = typer.Argument(None, help="Organisations (default: all you added or seeded)."),
            project: Optional[str] = ProjectOpt):
    """What each organisation says it does, and how sources describe its politics: Charity
    Commission activities and objects, Wikidata's description and political alignment or
    ideology, and Wikipedia's opening paragraph. Each fact keeps its source and licence."""
    from .profile import fetch_profiles
    store = open_store(project)
    ents = ([pick_entity(store, e) for e in entity] if entity else
            [e for e in store.entities() if e["type"] == "org" and e["added_by"] in ("user", "seed")])
    typer.echo(f"Profiling {len(ents)} organisations…")
    done, stored, warnings = fetch_profiles(store, profile_sources(store), ents)
    for w in warnings[:10]:
        typer.secho(f"  warning: {w}", fg=typer.colors.YELLOW)
    leaning = {r["entity_id"] for r in store.facts() if r["kind"] in ("alignment", "ideology", "described_as")}
    typer.echo(f"Done: {stored} facts for {done} of {len(ents)} organisations; "
               f"{len(leaning & {e['id'] for e in ents})} have a political description from a source. "
               "See them with `interlock app`.")
    store.close()


@app.command()
def tag(entity: str = typer.Argument(..., help="Organisation (name, ID or number)."),
        tags: Optional[list[str]] = typer.Argument(None, help="Tags to add, e.g. centre-right."),
        remove: bool = typer.Option(False, "--remove", help="Remove these tags instead."),
        project: Optional[str] = ProjectOpt):
    """Your own tags on an organisation, kept apart from what sources say. With no tags,
    lists the organisation's tags. People can't be tagged."""
    store = open_store(project)
    e = pick_entity(store, entity)
    try:
        for t in tags or []:
            (store.remove_tag if remove else store.add_tag)(e["id"], t)
    except ValueError as err:
        fail(str(err))
    now_tags = [t["tag"] for t in store.tags(e["id"])]
    typer.echo(f"#{e['id']} {e['name']}: " + (", ".join(now_tags) if now_tags else "no tags") + " (your tags)")
    store.close()


@app.command("app")
def app_cmd(port: int = typer.Option(0, help="Port to listen on (default: any free port)."),
            no_open: bool = typer.Option(False, "--no-open", help="Don't open a browser.")):
    """Open the local web app: overview, search, evidence, review queues, notes, graph and updates."""
    from .app import serve
    serve(port=port, open_browser=not no_open, echo=typer.echo)


@app.command()
def remove(entity: list[str] = typer.Argument(..., help="Entities to remove (name, ID or number)."),
           yes: bool = typer.Option(False, "--yes", help="Don't ask."),
           project: Optional[str] = ProjectOpt):
    """Delete entities and their links for good, plus anything left unlinked that a source
    found. Earlier review-log entries keep their text; `project delete` removes everything."""
    store = open_store(project)
    ents = [pick_entity(store, e) for e in entity]
    for e in ents:
        typer.echo(f"#{e['id']} {e['name']}")
    if not yes and not typer.confirm(f"Remove {len(ents)} entit{'y' if len(ents) == 1 else 'ies'} and their links?"):
        raise typer.Exit()
    for e in ents:
        if store.entity(e["id"]) is None:
            continue
        n = store.remove_entity(e["id"])
        typer.echo(f"Removed #{e['id']}: {n['claims']} links, {n['orphans']} entities left with no links.")


@app.command()
def seed(source: str = typer.Argument(..., help="Where the list comes from: wikidata."),
         instance_of: Optional[str] = typer.Option(None, "--instance-of",
                                                   help="Wikidata class, e.g. Q155271 (think tank); subclasses count."),
         item: Optional[list[str]] = typer.Option(None, "--item", help="Particular Wikidata items, e.g. Q1054214."),
         country: Optional[str] = typer.Option(None, "--country", help="Wikidata country, e.g. Q145 (United Kingdom)."),
         include_dissolved: bool = typer.Option(False, "--include-dissolved", help="Keep items with a dissolution date."),
         project: Optional[str] = ProjectOpt):
    """Add every organisation of one kind from Wikidata, with the company and charity
    numbers it records. Matched by ID, so nothing to resolve; remove any you don't want
    with `interlock remove`."""
    if source != "wikidata":
        fail("seed works with wikidata only, for now.")
    if not instance_of and not item:
        fail("Give --instance-of (a class) or one or more --item IDs.")
    store = open_store(project)
    wd = get_source(make_sources(store), "wikidata")
    try:
        items = wd.members_of_class(instance_of, country, include_dissolved, items=item)
    except SourceError as e:
        fail(str(e))
    added = known = numbers = 0
    for ref, others in items:
        if store.entity_for_ref(ref) is not None:
            known += 1
            continue
        eid = store.add_entity(ref.label, "org", added_by="seed")
        how = f"seed:{instance_of}" + (f"/{country}" if country else "") if instance_of else "seed:item"
        eid = store.confirm(eid, ref, how=how)
        for other in others:
            dup = store.link_identifier(eid, other, via=f"wikidata:{ref.value}")
            numbers += 1
            if dup is not None:
                typer.secho(f"  possible duplicate: #{eid} and #{dup} share {other.scheme}:{other.value}",
                            fg=typer.colors.YELLOW)
        added += 1
    with_no = sum(1 for _, o in items if not o)
    typer.echo(f"{len(items)} found on Wikidata: {added} added, {known} already in the project. "
               f"{numbers} company or charity numbers attached; {with_no} have neither, so "
               "`interlock resolve -s charity-commission` or `-s companies-house` can find them.")
    typer.echo("Check the list (`interlock list`) and remove any that don't belong.")


@app.command()
def mentions(entity: Optional[list[str]] = typer.Option(None, "--entity", "-e", help="Only these organisations."),
             review: bool = typer.Option(False, "--review", help="Confirm, organisation by organisation, "
                                         "that the register entries mean it."),
             project: Optional[str] = ProjectOpt):
    """Find MPs and peers whose registers of interests name the organisations you added or
    seeded: donors, payers, shareholdings, and roles in the Lords register.

    Matching is by name, so nothing is stored until you confirm: with --review, each
    organisation's entries are shown, and the ones you confirm are added and merged into it."""
    store = open_store(project)
    src = get_source(make_sources(store), "parliament")
    if entity:
        orgs = [pick_entity(store, e) for e in entity]
    else:
        orgs = [e for e in store.entities() if e["type"] == "org" and e["added_by"] in ("user", "seed")]
    if not orgs:
        fail("No organisations to look for. Add or seed some first.")
    typer.echo(f"Looking for {len(orgs)} organisations in the latest Commons register and the Lords register…")
    from .mentions import confirm_mentions, find_mentions, reject_mentions
    results, warnings = find_mentions(store, src, orgs)
    for w in warnings:
        typer.secho(f"  warning: {w}", fg=typer.colors.YELLOW)
    hits = len(results)
    for m in results:
        org, rows = m.org, m.rows
        people = m.people
        typer.secho(f"\n#{org['id']} {org['name']}: {len(rows)} register entr{'y' if len(rows) == 1 else 'ies'}, "
                    f"{people} MP{'s' if people != 1 else ''} or peer{'s' if people != 1 else ''}", bold=True)
        for who, pred, named, quote in rows[:8]:
            typer.echo(f"   {who} · {pred.replace('_', ' ')} · “{named}”" + (f": {quote[:90]}" if quote else ""))
        if len(rows) > 8:
            typer.echo(f"   … and {len(rows) - 8} more")
        if not review:
            continue
        ans = typer.prompt(f"   Do these entries mean #{org['id']} {org['name']}? y = yes, n = no, s = skip, q = stop",
                           default="s").strip().lower()
        if ans == "q":
            break
        if ans == "y":
            n = confirm_mentions(store, org["id"], m.claims)
            typer.echo(f"   Added {n} entr{'y' if n == 1 else 'ies'} and merged them into #{org['id']}.")
        elif ans == "n":
            reject_mentions(store, org["id"], m.claims)
            typer.echo("   Not added; won't be offered again.")
    if not hits:
        typer.echo("No register entries name these organisations.")
    elif not review:
        typer.echo("\nNothing has been added yet. To confirm the entries mean your organisations and add "
                   "them: interlock mentions --review")


@app.command()
def suggest(source: Optional[str] = typer.Option(None, "--source", "-s",
                                                help="Only parliament or electoral-commission."),
            review: bool = typer.Option(False, "--review", help="Go through each one: confirm, reject or skip."),
            project: Optional[str] = ProjectOpt):
    """Suggest MPs, peers and political donors who may be people already in the project.

    Matching is by first and last name, so each is only a suggestion. Confirming one adds
    that register's ID to the person, and the next `expand` follows it. Rejections are
    remembered. Nothing changes without --review and your answer."""
    from .suggest import SOURCES, person_suggestions
    store = open_store(project)
    sources = make_sources(store)
    if source:
        if source not in SOURCES:
            fail(f"suggest works with {' or '.join(SOURCES)}.")
        get_source(sources, source)
    people = sum(1 for e in store.entities() if e["type"] == "person")
    typer.echo(f"Checking {people} people against " + (source or ", ".join(s for s in SOURCES if s in sources))
               + ". Answers are cached for 30 days, so a second run is quick.")

    def progress(n, total):
        if n % 50 == 0 or n == total:
            typer.echo(f"  {n}/{total}", err=True)
    found, failed = person_suggestions(store, sources, source, progress)
    if failed:
        typer.secho(f"{failed} lookups failed (network); run again to retry them.", fg=typer.colors.YELLOW)
    if not found:
        typer.echo("No suggestions.")
        return
    # One entry per person and register: a donor often has several donor IDs.
    groups: dict[tuple[int, str], list] = {}
    for sg in found:
        groups.setdefault((sg.entity["id"], sg.source), []).append(sg)
    typer.echo(f"{len(groups)} people to check ({len(found)} possible IDs). A shared name is a lead, "
               "not a match: check the register entry before confirming.\n")
    confirmed = rejected = 0
    for i, ((eid, src_name), sgs) in enumerate(groups.items(), 1):
        e = store.entity(eid)
        if e is None:
            continue  # merged away by an earlier confirmation
        ids = store.id_text(e["id"], ", ") or "no IDs"
        typer.secho(f"{i}. #{e['id']} {e['name']} ({ids}): {src_name}", bold=True)
        for j, sg in enumerate(sgs, 1):
            typer.echo(f"   {j}) {sg.ref.label} ({sg.ref.scheme}:{sg.ref.value}): {sg.ref.description}")
            typer.echo(f"      why: {sg.reason}"
                       + (f"; already held by #{sg.held_by}, so confirming merges the two" if sg.held_by else ""))
        if not review:
            continue
        ans = typer.prompt("   Same person? Numbers to confirm (e.g. 1 or 1,3), n = none of these, "
                           "s = skip, q = stop", default="s").strip().lower()
        if ans == "q":
            break
        if ans == "n":
            for sg in sgs:
                store.reject_suggestion(e["id"], sg.ref)
            rejected += len(sgs)
            typer.echo("   Rejected; won't be suggested again.")
            continue
        try:
            picks = [int(x) for x in ans.replace(" ", "").split(",")] if ans != "s" else []
        except ValueError:
            picks = []
            typer.echo("   Skipped (didn't understand the answer).")
        for k in picks:
            if 1 <= k <= len(sgs):
                eid = store.confirm(eid, sgs[k - 1].ref, how="suggest")
                confirmed += 1
                typer.echo(f"   Confirmed #{eid} = {sgs[k - 1].ref.scheme}:{sgs[k - 1].ref.value}")
    if review:
        typer.echo(f"\n{confirmed} confirmed, {rejected} rejected."
                   + (" Run `interlock expand` to follow the new IDs." if confirmed else ""))
    else:
        typer.echo("\nTo confirm or reject them: interlock suggest --review")


@app.command()
def log(project: Optional[str] = ProjectOpt):
    """The project's review log: who decided what, and when."""
    store = open_store(project)
    for r in store.reviews():
        target = f"{r['target_type']} #{r['target_id']}" if r["target_id"] else r["target_type"]
        typer.echo(f"{r['at']}  {r['actor']}  {r['action']:<12} {target}  {r['detail']}")


@app.command()
def export(out: Path = typer.Argument(..., help="Folder to write to."),
           project: Optional[str] = ProjectOpt):
    """Export entities and claims as CSV (FollowTheMoney export to follow)."""
    store = open_store(project)
    counts = export_csv(store, out)
    typer.echo(f"Wrote {counts['entities']} entities and {counts['claims']} claims to {out}")
