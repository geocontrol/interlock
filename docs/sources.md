# Data sources and licences

*Draft, 11 December 2026. Check every licence against the source's own terms before first use and record the date checked. "To check" means not yet confirmed.*

**No scraping.** Only APIs, bulk downloads and documents the user supplies.

| Source | What it gives | Access | Licence | Checked | Fit |
|---|---|---|---|---|---|
| **Wikidata** | People, organisations, positions, board seats, ownership, party membership; stable IDs (QIDs) | SPARQL endpoint, API, dumps | CC0 | to check | Core: the main way to match names to IDs |
| **Companies House** (UK) | Company officers and directors, appointment history, people with significant control (PSC) | Free REST API (key needed), bulk files | To check (free reuse; terms on its site) | to check | Core for UK business links |
| **GLEIF** | Legal Entity Identifiers, parent and ultimate-parent companies | API, bulk files | CC0 | to check | Corporate ownership chains across countries |
| **Charity Commission** (England and Wales) | Charities, trustees, income, linked charities | API, bulk register extract | OGL v3 (to check) | to check | Art: museum and gallery trustee boards |
| **Electoral Commission** | Donations and loans to parties and candidates | Search site export, API | OGL v3 (to check) | to check | Media: political money |
| **Register of Members' Financial Interests** (House of Commons) | MPs' jobs, donations, shareholdings, gifts | Parliament data API | Open Parliament Licence (to check) | to check | Media: political links |
| **Register of Lords' Interests** | Peers' directorships, shareholdings | Parliament data API | Open Parliament Licence (to check) | to check | Media and art: many peers sit on arts boards |
| **Ministerial meetings and gifts** (gov.uk transparency) | Who ministers met, gifts and hospitality | CSV downloads | OGL v3 (to check) | to check | Media: lobbying access |
| **Register of Consultant Lobbyists** | Lobbying firms and their clients | Download | To check | to check | Media |
| **360Giving GrantNav** | Grants made by UK funders, including arts funders | API, downloads | Varies by funder (mostly CC BY or CC0) | to check | Art: who funds whom |
| **OpenSanctions** | Sanctioned people, politically exposed people (PEPs), linked companies; FollowTheMoney format | API, bulk | **CC BY-NC 4.0**: non-commercial only; commercial use needs a licence | to check | Useful for research; flag if Interlock is ever commercial |
| **OpenCorporates** | Company records worldwide | API | **Share-alike and attribution**; free API for public benefit, otherwise paid | to check | Optional; terms may not suit |
| **LittleSis** (US) | Power-mapping database of people and organisations | API, bulk | CC BY-SA (to check) | to check | Prior art and US data; share-alike applies to anything derived |
| **ULAN** (Getty) | Artists, collectors, dealers, patrons | SPARQL, dumps | ODC-By (to check) | to check | Art: historical collectors and dealers |
| **User-supplied corpus** | Articles, transcripts, annual reports, PDFs | Local files | The owner's terms; NDA corpora `local-only` | per corpus | Core input |

## Wikidata properties to start with
These need checking against the live property pages:
- People and roles: P39 position held, P108 employer, P463 member of, P102 member of political party
- Boards and leadership: P3320 board member, P488 chairperson, P169 chief executive officer, P1037 director/manager
- Ownership and structure: P127 owned by, P1830 owner of, P749 parent organization, P355 subsidiary, P112 founded by
