# Plan: version 1, "names in, links out"

*11 December 2026. Agreed; building on `feature/v1-core`.*

**Progress (updated 11 December):**
- Done: projects, add, resolve (interactive and `--pick`, per source), expand, merge, paths, boards, claims, claim confirm/reject, log, CSV export, project delete. Wikidata, Companies House, Charity Commission, Parliament and Electoral Commission (local export) sources, linked by ID where a source records another's ID (Wikidata company, officer and charity numbers; the register's company numbers). `duplicates` suggests likely same-person and same-organisation pairs for you to merge. Exports include attribution. `dataset` commands for downloaded exports. `view`: the graph viewer, served on 127.0.0.1 at a random link, or exported as one HTML file. First art-world test case run (11 December). `suggest` for MPs, peers and donors by name, with confirm and reject; `duplicates` also suggests a Companies House controlling body as the organisation it's named after. `seed` (Wikidata class or items), `mentions` (organisations named in the Commons and Lords registers, confirmed per organisation), `remove` (erase one entity: rule 1.1). Second test case run on 12 December. `app`: a local web app over all of this, with notes and link confirming. 102 tests. CI.
- Next: FtM export, adding and resolving names in the app, scrubbing names from earlier review-log entries on erasure.

## What it does
```
interlock project new <name>            # creates ~/.local/share/interlock/<name>/
interlock add "<name>" [--type person|org] [--hint "trustee, museum"]
interlock resolve                       # candidate matches from Wikidata and registers; you confirm each one
interlock expand [--depth 1]            # pull the links of confirmed entities from each source
interlock paths "<A>" "<B>"             # shortest paths, with evidence for each step
interlock view                          # local graph viewer in the browser
interlock export --ftm | --csv
interlock project delete <name>         # deletes everything for the project (R1.1)
```

## Sources, in build order
Each one is an adapter with the same shape: `search(name) -> candidates` and `links(entity_id) -> claims`.

| # | Source | Search by | Links it gives | Access |
|---|---|---|---|---|
| 1 | Wikidata | name, with type and hint | board member, chair, employer, member of, owned by, parent, party | SPARQL; no key |
| 2 | Companies House | officer and company search | appointments (director, secretary), people with significant control | API key (free, the user registers) |
| 3 | Charity Commission | charity and trustee name | trustees and the other charities they're trustees of | API key (to check) |
| 4 | Electoral Commission | donor and recipient name | donations and loans, with amount and date | API or CSV (to check) |
| 5 | Parliament registers | MP or peer | registered interests: jobs, shareholdings, donations | Parliament APIs (to check) |

API keys go in `~/.config/interlock/` or environment variables. They're never committed or logged.

## Storage
One SQLite file per project: `entities`, `identifiers` (QID, company number, officer ID, charity number), `claims` (subject, predicate, object, start, end, source, record ID or quote, retrieved, licence, confidence, review state), `reviews` (merges and claim decisions, append-only), `cache`. Claims map to FollowTheMoney types on export.

## Viewer
A local page served by `interlock view`: a graph (Cytoscape.js), filters by source, link type, date and confidence, an evidence panel for each link, and path highlighting. Unconfirmed links are drawn dashed.

## Tests
- A synthetic network ("Person A", "Example Holdings Ltd") with recorded, made-up API responses for every adapter.
- Tests for resolve (no automatic merge on name alone), paths, project delete (nothing left behind), and export.
- No live API calls in CI.

## Out of scope for version 1
Reading documents, the art and media setups, a hosted version, scheduled re-runs.

## Before building
- Check and record each source's licence and terms (`sources.md`).
- Choose the stack: Python 3.12, `httpx`, `followthemoney`, SQLite, Typer for the CLI, and a static viewer page.
