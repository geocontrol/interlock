# Brainstorm

*11 December 2026. Ideas and open questions to settle before building.*

## The core idea: claims, not facts
Every link in the graph is a **claim**: *Person A is a board member of Company B*. Each claim records:
- its **source**: a document in the corpus, or a register record
- the **retrieved date** and the **period it covers** (start and end dates, if known)
- the **quote** or **record ID** it rests on
- the source's **licence**
- a **confidence** level and a **review state** (machine-found, confirmed by a person, or rejected)

Two sources for the same link make it stronger. A source that contradicts it is shown too. The viewer can filter by confidence, date and source type.

## Pipeline
1. **Load a corpus.** PDFs, Word files, web pages you've saved, transcripts. Each corpus has a model policy (`local-only` or `claude-allowed`).
2. **Extract mentions.** Find people and organisations in the text.
   - local-only: GLiNER or spaCy running locally
   - claude-allowed: Claude, which is better at roles and relationships
3. **Extract relationships.** "Sits on the board of", "advises", "owns", "funds", "donated to", "member of". Keep each one tied to the sentence it came from.
4. **Resolve.** Match each mention to a known entity: a Wikidata ID, a company number, a charity number. Matching uses names plus context (role, dates, other organisations nearby). Uncertain matches go to a review queue.
5. **Enrich.** For each confirmed entity, pull its known links from the open registers (`sources.md`). Each link becomes a claim with its own provenance.
6. **Review.** A person confirms merges and important claims. Each decision is recorded: who, when, and why.
7. **Explore and export.** The graph viewer, paths between two names, an evidence panel for each link, and exports to FollowTheMoney JSON and CSV.

## Data model options
- **FollowTheMoney (FtM)** (recommended to try first). It's the open format behind OCCRP's Aleph and OpenSanctions (Python library, MIT licence). It already has Person, Organization, Company, PublicBody, Directorship, Ownership, Membership, Employment, Payment and Representation. Using it means Interlock's output can be loaded into Aleph and compared with OpenSanctions. We'd add our own provenance and review fields on top.
- **Our own small schema.** Simpler, but we'd end up rebuilding FtM.
- **Storage:** SQLite to start (one file per project, easy to delete whole). Add a graph database such as Neo4j or Kùzu only if path queries get slow.

## Telling people apart
This is the hardest part. Risks and ideas:
- **Different people with the same name.** Match on context, not names alone. Never merge automatically on a name match.
- **The same person under different names** (titles, maiden names, "Sir", initials). Use Wikidata's alternative names and Companies House officer IDs.
- **Companies House officer IDs** only group appointments the register already links. The same person can have several IDs.
- **Show the evidence for each merge,** and let a person undo it.

## Questions it should answer
- *Who links A and B?* The shortest paths, with the evidence for each step.
- *Who else is around A?* Everyone within one or two steps, filtered by type of link.
- *Which people sit on several boards in this set?* Interlocking directorates.
- *Where does the money come from?* Owners, donors and funders upstream of an organisation.
- *What changed?* Links that started or ended in a date range.

## Art world setup (ART Intelligence OS)
- Entities: museums, galleries, auction houses, art funds, freeports, foundations, collectors, trustees, sponsors.
- Sources: Charity Commission trustees and annual reports, Companies House, 360Giving grants, Wikidata (collectors, P3320 board member), ULAN, annual reports you collect yourself.
- Questions: sponsors linked to fossil fuels or arms; collectors who are trustees of the museums that show their collections; overlap between art-fund directors and museum boards.
- It ties in with CultureBlocs and fair-graph IDs later. **No scraping** of gallery or fair sites.

## Media setup (media impact analysis)
- Entities: media owners, publishers, journalists and columnists (by role), think tanks, lobbying firms, donors, parties, MPs and peers.
- Sources: Electoral Commission donations, the registers of interests, ministerial meetings, Companies House ownership chains, Wikidata (P127 owned by).
- Questions: who owns the outlet; which donors or think tanks link to the people quoted; how a story's sources connect to the businesses it covers.
- **The hack day dataset is under NDA:** `local-only`, nothing committed, and no outside AI services without the organisers' agreement.

## Ethics and law
- **UK GDPR:** profiling living people needs a lawful basis, which here is legitimate interests or the journalism and research exemptions. A DPIA comes before any hosted version.
- **Defamation:** a link shown is an implied claim. Show the evidence and the confidence, never just a line, and word links exactly as the source does.
- **Special category data:** political opinions count as special category. "Member of party X" from a public register is different from guessing someone's politics from an article. Don't infer it.
- **Right to object:** a hosted version would need a way for people to ask about or object to their entry.

## Tech options
- **Python core:** `followthemoney`, `gliner` or `spacy`, `rapidfuzz`, `httpx` for APIs, SQLite.
- **Claude** for relationship extraction where allowed (claude-sonnet-5-5 for bulk, claude-opus-5-5 for hard cases), with a test set to measure it against local models.
- **Viewer:** a local web page using Cytoscape.js or Sigma.js, served by the CLI (`interlock view`).
- **Reuse:** look at OrgGraph's data model and graph screens for ideas. Look at iscc-match for packaging and CLI layout.

## Open questions
*Questions 3, 4, 5 and the test case in 1 were answered on 11 December; see `decisions.md` 7–10 and `plan-v1.md`.*
1. **First test corpus.** Public, real-world and safe to commit references to? Or synthetic only, with real runs kept local? (Synthetic fixtures are required by rule; the question is what we test against by hand.)
2. **FtM or our own schema.** Try FtM first?
3. **Which registers come first?** Suggestion: Wikidata, Companies House, then Charity Commission.
4. **Smallest useful first version.** Suggestion: names in (a list you type, no corpus yet), Wikidata and Companies House lookups, a claims graph, a viewer with paths between names. Extracting from documents comes second.
5. **Tomorrow's hack day.** Try anything there, or keep Interlock separate for now?
6. **A list of names to watch.** Should it run again on a schedule and report new links? That raises the retention stakes.
7. ~~**Sharing results.**~~ Decided 11 December (`decisions.md` 11): no shareable graph. Interlock is a research tool; outputs are working material, and anything published is checked and reviewed first.
