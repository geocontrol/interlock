# Retention schedule: Interlock

*Service rule 1 (`CLAUDE.md`). One row per data store. A new table or file store isn't finished until it has a row here.*
*Written 11 December 2026. Periods are proposals until confirmed, each with a reason. Updated 13:45: entities, identifiers, candidates, claims, reviews and cache are built.*

**Job status:** ✓ built and running · ◌ planned (designed, not built).
**Classification (R1.4):** *none* · *personal* · *special category* · *sensitive*.
**Lawful basis:** legitimate interests (research into influence and accountability) or the journalism and research exemptions. To be confirmed in a DPIA before real data goes into any hosted version.

All stores below are **local**, under `~/.local/share/interlock/<project>/`. None are in the repo.

| Store | What it holds | Personal data? | Retention | At the end | Job |
|---|---|---|---|---|---|
| Corpus files | Documents the user supplies | Possibly; NDA corpora are confidential | Until the user deletes the project, or the end date set for that corpus | Hard delete of the files and everything derived from them | ◌ (version 2) |
| Datasets (`~/.local/share/interlock/datasets/`) | Exports the user downloaded and added, e.g. the Electoral Commission donations register, shared by all projects | *Personal* (donor names); postcodes left out on import | Until the user removes or replaces it; re-export to refresh | Hard delete with `interlock dataset remove`; claims already in projects stay until the project is deleted | ✓ |
| `entities`, `identifiers` | People and organisations, and their source IDs | *Personal* (names); party membership can be *special category* | As long as the project | Deleted with the project; erasing a single entity on request is ◌ planned | ✓ `interlock project delete` |
| `candidates` | Possible matches waiting for a decision | *Personal* (names, descriptions) | Until the entity is confirmed or marked no match | Deleted at that point | ✓ deleted on confirm or no match |
| `claims` | Links with source, record ID, dates, licence, confidence, review state | *Personal* | As long as the project | Deleted with the project or its entity | ✓ `project delete`; cascades from entities |
| `reviews` | Audit log: adds, confirms, merges, claim reviews, exports | Actor `local-user`; details can include names | As long as the project | Deleted with the project; append-only otherwise (triggers) | ✓ |
| `facts` | Sourced descriptions of organisations: Charity Commission activities and objects, Wikidata description, political alignment and ideology, Wikipedia summary and the political terms it uses, website | Organisations only, so mostly not personal; summaries can name founders | As long as the entity; a refresh replaces a source's facts | Deleted with the entity (cascade) and the project; merges move them | ✓ |
| `tags` | The user's own tags on organisations (for example a political label), kept apart from source facts | No: organisations only; people can't be tagged, because a political label on a person is *special category* data | As long as the entity | Deleted with the entity (cascade) and the project; merges move them. Adds and removals are in the audit log with the tag text | ✓ |
| `notes` | The user's own notes on an entity or a link | *Personal* (free text about people) | As long as the entity or link | Deleted with it (cascade), with `remove` and with the project; a merge moves notes to the kept entity. The audit log records that a note was added or deleted, not its text | ✓ |
| App jobs | Suggest and mentions results waiting for decisions, held in memory by `interlock app` | *Personal* | While the app runs | Gone when it stops | ✓ |
| `cache` | Wikidata, Companies House, Charity Commission and Parliament responses (bodies only; never request headers or keys) | *Personal* (public records) | 30 days, so registers stay current | Hard delete | ✓ swept every time the project opens |
| Temp files | Text extracted from documents mid-run | Possibly | End of run | Deleted; swept on next run | ◌ |
| Run logs | None yet: output goes to the terminal only | n/a | n/a | n/a | n/a |
| Exports | CSV and the viewer's HTML page (`view --export`; FtM planned) | *Personal* | The user manages them; each export's path is recorded in `reviews` | User deletes; `project delete` lists them | ✓ |
| API keys | `~/.config/interlock/config.yml` or environment variables, outside any project | No (credentials) | Until the user removes them | n/a | Never logged, cached or stored in a project; a warning is shown if the file is readable by others |
| Third-party AI (claude-allowed corpora only) | Prompts containing document text | Possibly | Provider's terms: to check | Provider deletes | n/a |
