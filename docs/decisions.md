# Decisions

## 11 December 2026: starting the project
1. **Name: Interlock.** After *interlocking directorates*.
2. **A new public repo, separate from OrgGraph.** OrgGraph is private and focused on security work. We'll look at its data model and graph screens for ideas, but copy no code yet.
3. **A general core first, with the art and media uses added later.** It's tested on public documents. Each use gets its own setup on top of the shared engine.
4. **Runs locally, with a model policy for each corpus.** The default is `local-only`; `claude-allowed` is opt-in per corpus. NDA corpora are always `local-only` unless the data owner agrees.
5. **Code licence: Apache 2.0.** Fetched data keeps its source's licence.
6. **Working data stays outside the repo**, in `~/.local/share/interlock/`. Fixtures are synthetic.

## 11 December 2026: the first version
7. **First version: names in, links out.** The user types a list of people or organisations. It looks them up, builds a graph of claims, and shows a viewer with paths between names. Reading documents comes in version 2.
8. **Sources in version 1: Wikidata, then Companies House, Charity Commission, Electoral Commission and the Parliament registers of interests.** Each source's licence is checked and recorded in `sources.md` before it's used.
9. **Hand test case: a public art-world one,** such as the trustee board of a major public museum. Results stay local; nothing about the case is committed apart from a role-level description.
10. **Kept separate from the 12 December Media Hack Day.** The focus there is iscc-match; ideas from the day are noted for later.

11. **A research tool, not a publishing tool** (11 December). Interlock researches real people by name; its graphs, viewer and exports are personal data and working material for the researcher. It doesn't publish or host graphs. Anything published from the research is checked at source and goes through a lawful basis, a DPIA for shared or hosted use, and editorial or legal review. This answers open question 7 in `brainstorm.md`.

12. **A local web app, not a hosted one** (12 December). `interlock app` puts the project, the review queues (suggest, mentions, duplicates, links), notes and the graph in one browser page. It answers only on 127.0.0.1 under a random token; changes also need the token in a request header, and requests from any other host or origin are refused, so another website open in the same browser can't read or change the data. Long lookups run as background jobs, one per project at a time. Adding names, seeding and resolving stay on the command line for now. Hosting it for others would need sign-in, the account rules (2.2 to 2.4) and a DPIA first.

## Still to decide
See the open questions in `brainstorm.md`.
