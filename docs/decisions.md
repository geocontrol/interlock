# Decisions

## 11 December 2026: starting the project
1. **Name: Interlock.** After *interlocking directorates*.
2. **A new public repo, separate from OrgGraph.** OrgGraph is private and focused on security work. We'll look at its data model and graph screens for ideas, but copy no code yet.
3. **A general core first, with the art and media uses added later.** It's tested on public documents. Each use gets its own setup on top of the shared engine.
4. **Runs locally, with a model policy for each corpus.** The default is `local-only`; `claude-allowed` is opt-in per corpus. NDA corpora are always `local-only` unless the data owner agrees.
5. **Code licence: Apache 2.0.** Fetched data keeps its source's licence.
6. **Working data stays outside the repo**, in `~/.local/share/interlock/`. Fixtures are synthetic.

## Still to decide
See the open questions in `brainstorm.md`.
