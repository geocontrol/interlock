# Interlock

**Status: brainstorm. Nothing is built yet.**

Interlock will take a set of documents, find the people and organisations in them (businesses, political parties, interest groups, charities, funders), and show how they connect, using public information. For example: *Person A sits on the board of Company B and also advises Company C, which funds Group D.*

The name comes from *interlocking directorates*, the research term for people who sit on several boards.

It's built for two uses:
- **ART Intelligence OS:** influence in the financial side of the art world, such as trustees, collectors, funders and art-market companies.
- **Media impact analysis:** the money, business and political links behind media coverage.

Both share one core engine, with a setup for each use added on top.

## How it will work

Planned parts are dashed. Today, every part is planned.

```mermaid
flowchart LR
  C[Corpus<br/>documents you supply]:::planned -.-> X[Extract<br/>people, organisations,<br/>relationships]:::planned
  X -.-> R[Resolve<br/>match to Wikidata IDs,<br/>company numbers]:::planned
  R -.-> E[Enrich<br/>open registers:<br/>Wikidata, Companies House,<br/>Charity Commission,<br/>Electoral Commission ...]:::planned
  E -.-> G[(Claims graph<br/>every link has a source,<br/>date, quote, licence)]:::planned
  H[Human review<br/>confirm merges<br/>and claims]:::planned -.-> G
  G -.-> V[Viewer<br/>graph, paths between<br/>two names, evidence]:::planned
  G -.-> O[Exports<br/>FollowTheMoney JSON, CSV]:::planned
  classDef planned stroke-dasharray: 5 5
```

- **Runs locally.** A command-line tool and a graph viewer on your own machine.
- **Every corpus has a model policy:** `local-only` (local models only, nothing leaves the machine) or `claude-allowed`.
- **Working data never goes in this repo.** It's stored in `~/.local/share/interlock/`. See `CLAUDE.md`.

## Documents
- [docs/brainstorm.md](docs/brainstorm.md): ideas, open questions and options
- [docs/decisions.md](docs/decisions.md): decisions so far
- [docs/plan-v1.md](docs/plan-v1.md): plan for version 1, "names in, links out"
- [docs/sources.md](docs/sources.md): data sources and their licences
- [docs/retention.md](docs/retention.md): retention schedule

## Status against the service rules
Rules: `CLAUDE.md` (from baseline design v0.1). Status at 13:26, 11 December 2026. Nothing is built yet, so every rule is a design gap to close.

| Rule | Status | Note |
|---|---|---|
| 1 Retention schedule | partial | `docs/retention.md` drafted for the planned local stores |
| 1.1 Hard deletes | gap | Planned: deleting a corpus deletes its claims, caches and exports |
| 1.2 Log pruning | gap | Planned: local run logs pruned after 30 days |
| 1.3 Media and temp cleanup | gap | Planned: temp extraction files cleared at the end of each run |
| 1.4 Data masking | gap | Fixtures are synthetic by rule. Masking matters once there's a hosted version |
| 1.5 Cold storage archiving | n/a | Local tool; archiving a project is an export plus delete |
| 2.1 Audit log | gap | Planned: record who confirmed each merge or claim, and when |
| 2.2 Login alerts | n/a | No accounts in the local version; needed if it's hosted |
| 2.3 Session timeouts | n/a | As 2.2 |
| 2.4 Activity history | n/a | As 2.2 |

Status values: ✓ met · partial · gap · n/a (with a reason).

## Licence
Code: Apache 2.0. Data that Interlock fetches keeps its source's licence (see `docs/sources.md`).
