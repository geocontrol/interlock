# Retention schedule: Interlock

*Service rule 1 (`CLAUDE.md`). One row per data store. A new table or file store isn't finished until it has a row here.*
*Written 11 December 2026. Periods are proposals until confirmed, each with a reason. Nothing is built yet.*

**Job status:** ✓ built and running · ◌ planned (designed, not built).
**Classification (R1.4):** *none* · *personal* · *special category* · *sensitive*.
**Lawful basis:** legitimate interests (research into influence and accountability) or the journalism and research exemptions. To be confirmed in a DPIA before real data goes into any hosted version.

All stores below are **local**, under `~/.local/share/interlock/<project>/`. None are in the repo.

| Store | What it holds | Personal data? | Retention | At the end | Job |
|---|---|---|---|---|---|
| Corpus files | Documents the user supplies | Possibly; NDA corpora are confidential | Until the user deletes the project, or the end date set for that corpus | Hard delete of the files and everything derived from them | ◌ `interlock project delete` |
| `entities` | People and organisations found or looked up | *Personal* (names, roles); party membership can be *special category* | As long as the project | Deleted with the project; a single entity can be erased on request | ◌ |
| `claims` | Links with source, quote, dates, licence, confidence | *Personal* | As long as the project | Deleted with the project or its entity | ◌ |
| `reviews` | Merge and claim decisions: who, when, why | User ID only | As long as the project | Deleted with the project | ◌ |
| API cache | Wikidata and register responses | *Personal* (public records) | 30 days, so registers stay current | Hard delete | ◌ cache sweep |
| Temp files | Text extracted from documents mid-run | Possibly | End of run | Deleted; swept on next run | ◌ |
| Run logs | Counts, timings, errors | No (by design: no names or quotes) | 30 days | Pruned | ◌ |
| Exports | FtM JSON, CSV, reports | *Personal* | The user manages them; the tool records where they were written | User deletes; the tool warns about exports when a project is deleted | ◌ |
| Third-party AI (claude-allowed corpora only) | Prompts containing document text | Possibly | Provider's terms: to check | Provider deletes | n/a |
