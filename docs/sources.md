# Data sources and licences

*11 December 2026. Check every licence against the source's own terms before first use and record the date checked. "To check" means not yet confirmed. Some official pages refuse automated fetching (marked 403); those need checking by hand in a browser.*

**No scraping.** Only APIs, bulk downloads and documents the user supplies.

| Source | What it gives | Access | Licence | Checked | Fit |
|---|---|---|---|---|---|
| **Wikidata** | People, organisations, positions, board seats, ownership, party membership; stable IDs (QIDs) | Action API (`wbsearchentities`, `wbgetentities`), SPARQL endpoint, dumps | **CC0 1.0** for structured data (Wikidata:Licensing). Query service: 60 s per query, 5 parallel per IP, 429 with Retry-After | ✓ 11 Dec 2026 | Core: the main way to match names to IDs |
| **Companies House** (UK) | Company officers and directors, appointment history, people with significant control (PSC) | Free REST API: key sent as HTTP Basic username with a blank password; create an application in the Developer Hub | Pages say "© Crown copyright" but don't name a licence; OGL not confirmed. Rate limit 600 requests per 5 minutes; persistent overuse can get an application banned | partial, 11 Dec 2026 | Core for UK business links. **Built:** officer and company search, appointments (past and present), company officers, people with significant control |
| **Wikipedia** (English) | An organisation's opening paragraph, for its profile, and the political terms it uses | REST API page summary; titles from Wikidata sitelinks only (no name search, no people's pages) | **CC BY-SA 4.0** (the site's API rightsinfo). Attribute and link each article; share-alike applies to anything built from the text | ✓ 12 Dec 2026 | Profiles: what a think tank does and how it's described. **Built:** `profile` |
| **GLEIF** | Legal Entity Identifiers, parent and ultimate-parent companies | API, bulk files | CC0 | to check | Corporate ownership chains across countries |
| **Charity Commission** (England and Wales) | Charities, trustees, income, linked charities | API (account and key from the Developer Hub), bulk register extract | **OGL v3.0** (Developer Hub terms v1.0, March 2021): acknowledge the source; don't use the logos; keys never in the source tree; personal data subject to UK GDPR. Bulk download page: 403 | ✓ API, 11 Dec 2026 | Art: museum and gallery trustee boards. **Built:** activities and legal objects for `profile` (`/charityoverview`, `/charitygoverningdocument`); charity search, trustees (and the other charities each sits on, linked by trustee ID), chairs, company number. Exempt charities (most national museums) aren't on the register |
| **Electoral Commission** | Donations to parties, MPs and other regulated donees | The search site's "Export CSV" option, downloaded by the user and added with `interlock dataset add` (no fetching by Interlock) | **To confirm:** the user found no licence statement on the search site (11 Dec 2026). Published under PPERA 2000. Exports say "licence to be confirmed" | partial, 11 Dec 2026 (user) | Media: political money. **Built:** donor and recipient search, one link per donor-recipient pair, company numbers linked to Companies House; postcodes dropped |
| **Register of Members' Financial Interests** (House of Commons) | MPs' jobs, donations, shareholdings, gifts | Interests API (interests-api.parliament.uk; OpenAPI spec) | **Open Parliament Licence v3.0**. The Parliament developer hub says "All data is made available under the Open Parliament Licence". No rate limits stated: space requests and back off on 429 | ✓ 11 Dec 2026 (read by the user) |  Media: political links. **Built:** payers, donors (Companies House numbers where given), gifts, visits, shareholdings |
| **Register of Lords' Interests** | Peers' directorships, shareholdings | Members API (no Lords interests endpoint listed) | **Open Parliament Licence v3.0** (covers all Parliament API data, per the developer hub). Lords register: `GET /api/LordsInterests/Register` (searchTerm, page) | ✓ 11 Dec 2026 (read by the user) | Media and art. **Built:** free-text entries parsed into roles, low confidence: many peers sit on arts boards |
| **Ministerial meetings and gifts** (gov.uk transparency) | Who ministers met, gifts and hospitality | CSV downloads | OGL v3 (to check) | to check | Media: lobbying access |
| **Register of Consultant Lobbyists** | Lobbying firms and their clients | Download | To check | to check | Media |
| **360Giving GrantNav** | Grants made by UK funders, including arts funders | API, downloads | Varies by funder (mostly CC BY or CC0) | to check | Art: who funds whom |
| **OpenSanctions** | Sanctioned people, politically exposed people (PEPs), linked companies; FollowTheMoney format | API, bulk | **CC BY-NC 4.0**: non-commercial only; commercial use needs a licence | to check | Useful for research; flag if Interlock is ever commercial |
| **OpenCorporates** | Company records worldwide | API | **Share-alike and attribution**; free API for public benefit, otherwise paid | to check | Optional; terms may not suit |
| **LittleSis** (US) | Power-mapping database of people and organisations | API, bulk | CC BY-SA (to check) | to check | Prior art and US data; share-alike applies to anything derived |
| **ULAN** (Getty) | Artists, collectors, dealers, patrons | SPARQL, dumps | ODC-By (to check) | to check | Art: historical collectors and dealers |
| **User-supplied corpus** | Articles, transcripts, annual reports, PDFs | Local files | The owner's terms; NDA corpora `local-only` | per corpus | Core input |

## Bundled code

| Code | Use | Licence |
|---|---|---|
| Cytoscape.js 3.30.2 | Draws the graph in the viewer; shipped inside the package so the page loads nothing from the internet | MIT (`src/interlock/viewer/cytoscape.LICENSE`) |

## Attribution and personal data

Exports include an `ATTRIBUTION.txt` with the statement for each source used (`src/interlock/licences.py`).

- **Open Parliament Licence v3.0** (read 11 December 2026). You may copy, publish, adapt and use commercially. You must include this statement, with a link to the licence where possible: *"Contains Parliamentary information licensed under the Open Parliament Licence v3.0."* No suggestion of official status or endorsement. The Royal Arms and the Crowned Portcullis may not be used.
- **Open Government Licence v3.0** (Charity Commission): *"Contains public sector information licensed under the Open Government Licence v3.0."*
- **The licences don't cover personal data.** The Open Parliament Licence excludes "personal data in the information", and so does the OGL. Processing the names and roles of living people relies on UK GDPR: legitimate interests, or the journalism and research exemptions. That's why a DPIA comes before any hosted or shared use.

## Wikidata properties to start with
These need checking against the live property pages:
- People and roles: P39 position held, P108 employer, P463 member of, P102 member of political party
- Boards and leadership: P3320 board member, P488 chairperson, P169 chief executive officer, P1037 director/manager
- Ownership and structure: P127 owned by, P1830 owner of, P749 parent organization, P355 subsidiary, P112 founded by
- IDs in other registers (used to link entities by ID): P2622 Companies House company ID, P5297 Companies House officer ID, P3057 Charity Commission number
