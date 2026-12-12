# Interlock

**Status: pre-alpha.** Version 1 is being built on the `feature/v1-core` branch. All five version 1 sources work: Wikidata, Companies House, the Charity Commission, the Parliament registers and the Electoral Commission (from an export you download). So does the graph viewer, and the first public art-world test case has been run (results stay local; see `docs/notes.md`).

Interlock will take a set of documents, find the people and organisations in them (businesses, political parties, interest groups, charities, funders), and show how they connect, using public information. For example: *Person A sits on the board of Company B and also advises Company C, which funds Group D.*

> **Interlock researches real people.** It looks up living people by their real names in public registers and links them to organisations, money and politics. Everything it produces (projects, graphs, the viewer, exports) is **personal data and research working material** for the person doing the research.
>
> It is **not** a graph to publish or a toy to put online. Don't host the viewer, post exports, or share a project's graph as it stands. A link in the registers is a lead to check, not a finding: names get confused, roles end, and register entries can be wrong. Anything published from this research goes through the usual checks first: a lawful basis under UK GDPR (legitimate interests or the journalism exemption), a DPIA for any shared or hosted use, verification of each claim at its source, and editorial or legal review. See [Responsible use](#responsible-use).

The name comes from *interlocking directorates*, the research term for people who sit on several boards.

It's built for two uses:
- **ART Intelligence OS:** influence in the financial side of the art world, such as trustees, collectors, funders and art-market companies.
- **Media impact analysis:** the money, business and political links behind media coverage.

Both share one core engine, with a setup for each use added on top.

## How it will work

Planned parts are dashed.

```mermaid
flowchart LR
  C[Corpus<br/>documents you supply<br/>version 2]:::planned -.-> X[Extract<br/>people, organisations,<br/>relationships]:::planned
  N[Names you type] --> R
  X -.-> R[Resolve<br/>match to Wikidata IDs;<br/>you confirm each one]
  R --> E[Expand<br/>Wikidata ✓, Companies House ✓,<br/>Charity Commission ✓, Parliament ✓,<br/>Electoral Commission ✓ (your export)]
  E --> G[(Claims graph<br/>every link has a source,<br/>date, record ID, licence)]
  H[Human review<br/>confirm or reject claims] --> G
  G --> P[Paths between two names,<br/>shared board seats]
  G --> V[Graph viewer ✓<br/>filters, evidence, paths]
  G --> O[Exports<br/>CSV ✓, FollowTheMoney planned]
  classDef planned stroke-dasharray: 5 5
```

- **Runs locally.** A command-line tool and a graph viewer on your own machine.
- **Every corpus has a model policy:** `local-only` (local models only, nothing leaves the machine) or `claude-allowed`.
- **Working data never goes in this repo.** It's stored in `~/.local/share/interlock/`. See `CLAUDE.md`.

## Responsible use

- **Who it's for:** a researcher or journalist working on their own machine, investigating influence, money and conflicts of interest.
- **What it holds:** real names, roles, donations and register entries of living people, drawn from public sources. Public doesn't mean free of data protection: UK GDPR still applies, and the open licences (OGL, Open Parliament Licence) don't cover personal data.
- **Where it lives:** in `~/.local/share/interlock/`, never in this repo, never on a hosted server. The viewer only answers on your own machine.
- **Same name isn't same person.** Interlock never merges people by name. You confirm every match, and suggestions based on names (`suggest`, `duplicates`) are only suggestions. Rejections are remembered.
- **Before anything leaves your machine:** check each claim at its source record, keep only what the story needs, and have a lawful basis and a DPIA in place. An exported viewer page or CSV contains everyone in the project, not just the people you're writing about.
- **Code and tests use made-up people only** ("Person A", "Example Holdings Ltd"). Docs, notes and commits describe real cases by role, never by name.

## Using it

```bash
uv tool install -e .                       # puts `interlock` on your PATH, running this checkout
# for development: uv venv && uv pip install -e '.[dev]'
interlock project new my-research          # data goes in ~/.local/share/interlock/my-research/
interlock add "Example Gallery Trust" --type org --hint "art museum"
interlock add "Person A" --type person --hint "trustee"
interlock resolve                          # shows Wikidata candidates; you pick, skip or say none
interlock resolve -s companies-house       # match the same names to company numbers and officer IDs
interlock resolve -s charity-commission    # match organisations to charity numbers
interlock resolve -s parliament            # match people to MPs and peers (current and former)
interlock dataset add electoral-commission ~/Downloads/results.csv   # once: the donations export you downloaded
interlock resolve -s electoral-commission  # match donors and recipients; pick several IDs at once with 1,3
interlock expand --depth 2                 # fetches links for confirmed entities from every source
interlock duplicates                       # suggests people who may be the same (same name, same organisation)
interlock merge 4 17 --reason "same officer, same date of birth"   # you confirm duplicates
interlock paths "Person A" "Example Media Group"
interlock boards                           # people with board or leadership roles at 2+ organisations
interlock claims "Person A"                # every link, with source and record ID
interlock claim reject 12 --reason "different person"
interlock log                              # who decided what, and when
interlock expand --all -s electoral-commission  # check every company in the project against the donations register
interlock seed wikidata --instance-of Q155271 --country Q145   # every organisation of one kind (here: UK think tanks), with their company and charity numbers
interlock seed wikidata --item Q1054214    # particular organisations by Wikidata ID
interlock remove "Some Org"                # delete an entity and its links for good
interlock mentions [--review]              # MPs and peers whose registers name your organisations; stored only when you confirm
interlock suggest                          # people who may be MPs, peers or political donors (by name: leads only)
interlock suggest --review                 # confirm or reject each; confirmed IDs are followed by the next expand
interlock boards --current                 # people on 2+ boards, counting only seats that haven't ended
interlock profile                          # what each organisation does, and how sources describe its politics
interlock tag ORG centre-right             # your own tag on an organisation (--remove to take it off)
interlock app                              # local web app: overview, search, evidence, review queues, notes, graph, updates
interlock view                             # the graph in your browser: filters, evidence, paths
interlock view --export graph.html         # one self-contained page (holds personal data)
interlock export ./out                     # entities.csv and claims.csv
interlock project delete my-research       # removes everything; lists exports to delete by hand
```

**API keys** go in `~/.config/interlock/config.yml` (run `chmod 600` on it), or in environment variables:

```yaml
companies-house: <key>              # or INTERLOCK_COMPANIES_HOUSE_KEY
charity-commission-primary: <key>   # or INTERLOCK_CHARITY_COMMISSION_KEY
```

Keys are never printed, cached or stored in a project, and tests never read them.

Tests use made-up people and organisations and never touch the network: `pytest`.

**Known limits of the Wikidata source:**
- Coverage of board members and trustees is thin. For example, Wikidata records no board members for one major UK museum group. The UK registers (next on the list) matter more for that.
- Anything that isn't a person counts as an organisation. Artworks and objects (anything with a creator, inventory number, collection or material) are skipped, with a warning showing how many.
- The query service can be slow. Lookups are cached for 30 days, and each incoming-link question is sent separately so that one slow answer doesn't stop the rest.

**Known limits of the Companies House source:**
- One person can have several officer IDs, and people with significant control have no ID that works across companies. Interlock never merges these by name. When a source states two records share an ID (for example, Wikidata gives a company number), Interlock flags the possible duplicate and you decide with `interlock merge`.
- Past appointments are included, with their end dates.
- Requests are spaced at least 0.6 seconds apart (the limit is 600 per 5 minutes), and `expand` stops at 50 lookups by default.

**Known limits of the Charity Commission source:**
- It covers England and Wales only. Exempt charities aren't on the register, and that includes most national museums and many universities.
- The register can't be searched by trustee name, so people are reached through their charities. Trustee IDs are the same across charities, so links between boards are followed by ID.
- A charity's company number comes from the register itself, so the same `expand` also fetches its board from Companies House. The same person then appears with a trustee ID and an officer ID: `interlock duplicates` suggests these pairs, and you confirm each with `merge`.

**Known limits of the Parliament source:**
- MPs' interests come from the Commons register's structured fields: payers, donors (linked to Companies House by number where the register gives one), gifts, visits and shareholdings. Family members and land and property are left out.
- Peers' interests are free text. Roles and organisations are parsed from it ("Director, Example Ltd") and marked low confidence, with the original text kept as the quote. Entries that name no organisation are skipped.
- Payers, donors and organisations with no ID are unique to one member's register. The same name in two registers stays as two entities until you merge them: `interlock duplicates` suggests matches.
- Exports carry the attribution the Open Parliament Licence v3.0 asks for.

**Known limits of the Electoral Commission source:**
- It reads the CSV you export from the search site; Interlock doesn't fetch from the site. Re-export and run `dataset add` again to refresh it.
- The local copy leaves out postcodes. Returned and forfeited donations are left out.
- One donor can appear under several donor IDs. `resolve` lists them separately with their totals, and you can pick several at once when you can see they're the same.
- Each donor-recipient pair is one link, summarising the count, total, first and last dates and the reference numbers. Expanding a party keeps its 100 largest donors.
- The reuse licence isn't stated on the search site, so it's recorded as to confirm and exports say so.

## Documents
- [docs/notes.md](docs/notes.md): running notes, findings, and what's waiting on the user
- [docs/brainstorm.md](docs/brainstorm.md): ideas, open questions and options
- [docs/decisions.md](docs/decisions.md): decisions so far
- [docs/plan-v1.md](docs/plan-v1.md): plan for version 1, "names in, links out"
- [docs/sources.md](docs/sources.md): data sources and their licences
- [docs/retention.md](docs/retention.md): retention schedule

## Status against the service rules
Rules: `CLAUDE.md` (from baseline design v0.1). Status at 14:15, 12 December 2026. This is a local, single-user tool, so the account rules don't apply until there's a hosted version. `interlock app` is local too: 127.0.0.1 only, behind a random token, with no sign-in.

| Rule | Status | Note |
|---|---|---|
| 1 Retention schedule | ✓ | `docs/retention.md` covers every store built so far |
| 1.1 Hard deletes | partial | `project delete` removes the whole project and lists exports to delete by hand. `remove` hard-deletes one entity, its links and anything left unlinked; earlier review-log entries still hold the name (append-only), and the 30-day cache may hold source answers that mention it |
| 1.2 Log pruning | n/a | No log files yet; output goes to the terminal only. The review log is kept for the life of the project |
| 1.3 Media and temp cleanup | n/a | No uploads or temp files yet (version 2 adds documents) |
| 1.4 Data masking | partial | Tests and fixtures are synthetic by rule. No masking on screen: it's a local research tool |
| 1.5 Cold storage archiving | n/a | Local tool; archiving a project means export plus delete |
| 2.1 Audit log | partial | `reviews` table: append-only (enforced by triggers), written in the same transaction as each add, confirm, merge, claim review, note (that one was written, not its text), dismissal and export, from the CLI or the app. Actor is `local-user`; no IP or device on a local tool |
| 2.2 Login alerts | n/a | No accounts in the local version; needed if it's hosted |
| 2.3 Session timeouts | n/a | As 2.2. The app has no sessions: its token lasts until you stop it |
| 2.4 Activity history | n/a | As 2.2 |

Status values: ✓ met · partial · gap · n/a (with a reason).

## Licence
Code: Apache 2.0. Data that Interlock fetches keeps its source's licence (see `docs/sources.md`).
