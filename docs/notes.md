# Project notes

Running notes: what we tried, what we found, what's waiting. Newest first. Decisions go in `decisions.md`; this file holds the reasons and findings behind them.

The project report page (a private artifact) summarises these notes. Its source is in `~/TPM/interlock-report/`, outside this repo.

---

## 12 December 2026

### 13:39 · Second test case: a whole sector from Wikidata
A second hand test, run for the Media Hack Day on public registers only (nothing from the hack day's dataset). Results stay in the user's data folder (project `think-tanks`).

**New commands**
- **`seed wikidata --instance-of <class> --country <country>`** adds every organisation of one kind, counting subclasses, and country given directly or through the headquarters. It brings in company and charity numbers where Wikidata has them. **`--item Q…`** adds particular organisations. Item IDs are checked before they go into the query.
- **`remove`** hard-deletes one entity, its links, and anything left unlinked that a source found (rule 1.1). The audit entry holds counts, not the name.
- **`mentions`** finds MPs and peers whose registers name the organisations. Commons: the latest register's CSV export (one zip of about 4,000 entries) is searched by its donor, payer and organisation columns, then the member's entries come through the existing adapter. Lords: the register search, keeping only entries with the exact name. **Nothing is stored until the user confirms, organisation by organisation.**

**What the run showed**
- **Wikidata is incomplete for this sector:** 107 items typed as think tanks, but several well-known ones are typed "research institute", "pressure group" or just "organization". 24 were added by ID after a check of their descriptions. The headquarters property (P159) shows several sharing one street address: worth following later.
- **Register IDs:** 66 came with numbers from Wikidata; the user approved 26 more exact-name matches (6 uncertain ones left out). 57 still have none: many are university centres or unincorporated societies.
- **3,134 links.** Only 2 people sit on two think-tank boards now by ID, and 4 pairs by name; 94 same-name overlaps across all past seats. Board interlocks between think tanks are rare; the links run outwards, to companies and politics.
- **Money, by ID:** 40 donation links in the party donations register, all from the think tanks' own company numbers, most from one organisation. 6 gifts or donations to MPs in the Commons register, by company number.
- **By name, for confirmation:** 13 organisations named in 25 register entries.

**Problems found and fixed**
1. **One-word names matched ordinary words** in the Lords' free text ("SustainAbility" matched "sustainability"): 11 false entries. One-word names now have to appear exactly as written, capitals included.
2. **`mentions` stored entries before confirmation**, so those false matches went into the project. It now stores nothing until confirmed; the earlier entries were removed with `remove` (31 register-name entities, 29 members left unlinked).
3. Two companies share one think tank's name; only one is the seeded organisation. `duplicates` doesn't yet suggest same-name organisations that both have company numbers.
- 94 tests.

## 11 December 2026

### 21:25 · `suggest`, and controlling bodies in `duplicates`
- **`interlock suggest`** checks every person in a project against Parliament and the donations register by first and last name (middle names dropped), keeping only exact first-and-last matches. Peers are listed by title, so a peer with the same surname returned by Parliament's search for the name is shown with "check the first names".
- It lists by default and changes nothing. **`--review`** goes through one person at a time: pick one or several IDs (a donor often has several), `n` for none, `s` to skip. Confirming adds the ID, so the next `expand` follows it. **Rejections are written to the review log** and not suggested again.
- **`duplicates`** now also suggests a Companies House controlling body with no company number whose name contains another organisation's name ("The Board of Trustees of the X" and "X"). Generic words alone (gallery, trust, museum …) don't count.
- **On the test case:** 22 people to check (19 against the donations register, 85 possible donor IDs between them; 3 against Parliament), 31 s. `duplicates` suggests exactly one controlling body: the museum's board of trustees and the museum's own entry, the join that was missing. A first version also suggested the museum's members' scheme, because "members" was treated as a governing-body word; fixed.
- 87 tests.

### 19:07 · Research tool, not a publishing tool
- The user asked for the docs to be clear that Interlock researches real people by name and isn't a toy to publish online.
- README: a notice at the top and a "Responsible use" section. Project rules (`CLAUDE.md`): a "What this is" section. `decisions.md` 11 records it and closes open question 7 (no shareable graph).
- The viewer shows a notice under the header on every page, including exported ones; `view` and `view --export` say the same in the terminal.

### 15:41 · Viewer on the test case
- The full test case (1,509 entities, 2,043 links) took **24 s** to lay out, with nothing on screen meanwhile.
- Graphs with more than 800 links now **start with current roles only**: 475 entities, 1.7 s. The page says so, shows "Laying out…" while it works, and uses fewer layout passes on big graphs.
- **Bug fixed:** a donation's end date is its last payment, so "current only" hid every donation. Donations, gifts, visits and payments now stay visible under that filter.

### 15:37 · First art-world test case
Run in the user's own data folder (project `art-case`); nothing about it is committed beyond this description. Anchors: a national arts academy that is a registered charity and a company, and a national museum group (Wikidata) with its trading company (Companies House). Two steps out.

**Numbers**
- 239 online lookups, about 7 minutes in all, most of it Wikidata. **1,509 entities, 2,043 links**: Companies House 1,932, Charity Commission 86, Wikidata 16, Electoral Commission 9.
- 1,595 of 2,043 links have an end date: Companies House keeps resigned appointments.
- **People on 2+ boards:** 129; **73 counting only current seats**. 19 people currently sit on 2+ charity boards.
- **Same-person suggestions:** 60 (35 trustee-to-officer, 24 officer-to-officer, 1 trustee-to-Wikidata).
- **Political money, by ID:** 9 companies in the graph are recorded as donors under their company number. They give to 6 recipients (3 of them individual politicians), 3 to 7 steps from the academy. All 9 have a director in the board network.
- **By name only (suggestions, nothing recorded):** of 469 people, 19 share a first and last name with an individual donor and 3 with an MP or peer; 2 match both.
- **The academy and the museum's trading company** are 4 steps apart, by 5 different paths, all through company directorships.

**Problems found and fixed**
1. **Companies acting as directors topped `boards`.** The top three, with 251, 126 and 116 appointments, were corporate-services companies. `boards` now lists people only (`--include-orgs` brings them back), and `--current` counts only seats that haven't ended.
2. **Searches matched inside words.** The Charity Commission and the donations register both matched "Tate" in "estate". Both now match whole words.
3. **Middle names hid matches.** Searching by full register name found 7 donors and 0 MPs or peers; first and last name found 19 and 3. `resolve` now retries a person by first and last name when the full name finds nothing.
4. **Company donors weren't linked from the company side.** Only donor-to-company worked. Now `expand` also looks up each company number in the donations register (by ID). `expand --all -s electoral-commission` checks every company in a project in seconds: 1,010 checked in 6 s.
5. **Reruns never got further.** Cached answers counted towards `--max-lookups`, so "run again" redid the same lookups. Only requests to online services count now.

**Still open**
- **The museum isn't joined to its own trading company.** Companies House names the museum's board of trustees as the controlling body, but that record and the museum's Wikidata entry are separate entities, and `duplicates` doesn't suggest them. Merging them is the user's call (`interlock merge`). Organisation suggestions only cover Parliament's free-text names so far.
- **Wikidata is slow:** most of the run time. The 30-day cache makes reruns quick.
- One officer ID had more than 250 appointments, a corporate secretary; the list stops at 250.
- 80 tests.

### 15:18 · Graph viewer
- **`interlock view`** serves the project's graph on 127.0.0.1 only, at a link with a random token; other paths return 404. No request logging, `no-store` caching and a content security policy that blocks outside requests.
- **Cytoscape.js 3.30.2 (MIT) is bundled** in the package with its licence, so the page loads nothing from the internet. `view --export file.html` writes one self-contained page and records the export in the audit log.
- **The page:** filters by source, kind of link, lowest confidence and current links; an evidence panel for each person and link (record, dates, licence, quote, source link); shortest paths between two picked entities (up to 5), with evidence for each step. Low-confidence links are dashed; entities you added or confirmed are ringed. Rejected links are left out.
- **Checked in headless Chrome** with made-up data: search, path (5 steps), evidence, filters all worked; no outside requests, no script errors. Names are escaped so a name can't break out of the page's script.
- 72 tests.

### 15:06 · Electoral Commission source (from the user's export)
- **No licence statement on the search site.** The user couldn't find one, but the site has an "Export CSV" option. Interlock reads that export; it never fetches from the site. Exports say "licence to be confirmed".
- **The export is the whole register:** 95,142 donations, 2001–2026, 29 columns.
  - IDs: `DonorId` (one name per ID, except 113 of 51,948) and `RegulatedEntityId` (always one name).
  - `CompanyRegistrationNumber` is filled for 17,102 donations, which link to Companies House by ID.
  - 5,969 donor names appear under more than one donor ID, so `resolve` now takes several picks at once ("1,3").
- **Postcodes are dropped** when the dataset is added: personal data Interlock doesn't need. Returned and forfeited donations are skipped.
- **One link per donor-recipient pair**, with count, total, first and last dates, and reference numbers. A party has up to about 29,000 donations, so expanding one keeps its 100 largest donors.
- **Bug found and fixed:** `store.identifiers()` returned one ID per scheme. An entity with two officer IDs or two donor IDs showed and expanded only one. It now returns every ID, and `expand` follows each. Test added.
- **Live run** in a scratch folder:
  - Dataset added in seconds, all rows kept, no postcode column.
  - A search takes under a second.
  - One party has 745 donors; 100 kept.
  - Counts only; folder deleted.
- 67 tests.

### 14:49 · Parliament source (check 4 done)
- **The user found the Lords endpoint** in the Members API: `GET /api/LordsInterests/Register` (with `searchTerm`, `page` and `includeDeleted`). Searching by a member's display name returns their entry. The code keeps only the entry whose member ID matches.
- **The Commons register is structured** (Interests API `/api/v1/Interests?MemberId=`):
  - Employment has `PayerName` and `IsPaidAsDirectorOfPayer`.
  - Donations and gifts have `DonorName`, `DonorCompanyName`, `DonorStatus` and `Value`.
  - Shareholdings have `OrganisationName`.
  - Donors from outside the UK carry `DonorCompanyIdentifier` with source "Companies House": in a sample of 300, 72 had one. Those link to Companies House by ID.
- **Left out by choice:** family members, who are private individuals, and land and property.
- **The Lords register is free text.** A small parser picks out the role and organisation, for example "Director, Example Ltd" or "Trustee of Example Trust". Results are low confidence, with the original text as the quote.
- **Organisations with no ID** are keyed per member, so a shared name never merges organisations across registers. `duplicates` now also suggests organisation pairs where one side came from free text.
- **Live check:**
  - One MP: 11 links in 0.9 seconds (party plus 10 donors, one linked to Companies House).
  - One peer: 13 links in 0.7 seconds (12 of 15 register entries parsed, plus party).
  - Counts only; nothing kept.
- **Bug found live:** `Value` sometimes arrives as a string, and formatting it crashed. Fixed with a tolerant money formatter. 59 tests.

### 14:42 · Parliament APIs covered by the licence (check 3 done)
- The user read the Parliamentary API page on the developer hub: "All data is made available under the Open Parliament Licence." That covers the Members' Interests API and the Members API.
- No rate limits stated. Requests will be spaced out, with back-off on 429, as for the other sources.
- Still open: check 4 (is there an API for the Lords' register of interests?) and check 1 (Electoral Commission).

### 14:41 · Open Parliament Licence confirmed (check 2 done)
- The user read the licence page. It's **version 3.0**. Reuse, adaptation and commercial use are allowed.
- **Attribution required:** *"Contains Parliamentary information licensed under the Open Parliament Licence v3.0."* plus a link to the licence where possible. No suggestion of endorsement, and no use of the Royal Arms or the Portcullis.
- **Personal data is excluded from the licence**, as it is from the OGL. Names and interests of MPs and peers are processed under UK GDPR, not the licence, which confirms the DPIA step in the rules.
- Exports now write an `ATTRIBUTION.txt` with the statement for each source used, plus a note about personal data. 46 tests.

### 14:26 · Report page, notes, and licence checks for the user
- Started this notes file and the project report page.
- Licence pages for three sources refuse automated fetching (403), so a person must read them in a browser. The checklist is under "Waiting on the user" below.

### 14:22 · Charity Commission source
- **Endpoints**, checked live and recorded by field name only:
  - `/searchCharityName/{name}` returns 404 when nothing matches.
  - `/allcharitydetailsV2/{number}/{suffix}`
  - `/charitytrusteeinformationV2/{number}/{suffix}`
  - The key goes in the `Ocp-Apim-Subscription-Key` header.
- **Trustee IDs are shared across charities.** The trustee endpoint returns one row per trustee and other charity that trustee sits on. The same `trustee_id` appears in both charities' lists. So boards link by ID, without matching names.
- **Each charity record gives its company number** (`charity_co_reg_number`). That links the charity to Companies House by ID, so one `expand` pulls both boards.
- **There's no search by trustee name.** People are reached through their charities.
- **Exempt charities aren't on the register.** That covers most national museums and many universities. Their boards need another source, such as gov.uk public appointment lists (to explore).
- **Live test on one registered arts charity** (4 seconds, 2 lookups):
  - Charity Commission: 20 trustee links.
  - Companies House: 159 directorships and 6 secretary roles.
  - The new `duplicates` command suggested 31 pairs: 16 trustee-to-officer and 15 officer-to-officer.
  - The data was deleted afterwards.

### 14:16 · Companies House source and merging
- **Endpoints used:**
  - Officer and company search
  - `/officers/{id}/appointments`
  - `/company/{n}`, `/company/{n}/officers` and `/company/{n}/persons-with-significant-control`
- **One person can have several officer IDs.** People with significant control have no ID that works across companies. Both are left for a person to merge.
- **Wikidata records Companies House IDs** in P2622 (company) and P5297 (officer). Interlock attaches them to the entity by ID. If another entity already holds the ID, it's flagged, never merged automatically.
- **Live test from one arts trading company** (two steps out, 15 lookups, 10 seconds):
  - 188 links: 178 directorships, 8 secretary roles, 1 significant-control record and 1 membership.
  - 11 people or organisations with board roles at two or more organisations.
  - The data was deleted afterwards.
- **The key file was readable by other users.** Interlock now warns about this whenever the file is read.

### 13:46 · Core and Wikidata source
- **The query service is slow and erratic.** A one-line query took 19 seconds, and the combined query timed out at 60 seconds. Rewritten to use:
  - the Action API (`wbsearchentities`, `wbgetentities`) for most lookups
  - one small SPARQL query per property, only for links pointing at an entity
  - The live lookup now takes about 25 seconds.
- **Museums "own" their artworks** through P127. 110 of one museum group's 115 links were paintings. Anything with a creator, inventory number, collection or material (P170, P217, P195, P186) is now skipped, with a warning showing the count.
- **Wikidata records no board members** for that museum group. That's thin coverage for trustees, and it's why the UK registers matter.

### 13:28 · Project started
- Name, scope and the first-version plan are in `decisions.md` (items 1–10).

---

## Waiting on the user

### Licence checks to do in a browser
The automated check couldn't read these pages. For each one, note the licence name and version, any attribution wording, and any limits on reuse or automated use.

1. ~~**Electoral Commission: donations and loans.**~~ 11 December: no licence statement found; the site's CSV export is used as a user-supplied dataset. The licence stays "to confirm": worth asking the Commission directly before publishing anything built on it. Original note: Start at https://search.electoralcommission.org.uk/ (the page exists but refused automated fetching).
   - Look for the footer links "Copyright", "Terms" or "Using our data" on the search site or on electoralcommission.org.uk.
   - Find out: is the data under the Open Government Licence v3.0? Is there an export (CSV) or API, and does it have terms of use? Are there any limits on reusing donor names?
2. ~~**Open Parliament Licence.**~~ Done 11 December: v3.0, attribution statement recorded in `sources.md`.
3. ~~**Register of Members' Financial Interests API.**~~ Done 11 December: the developer hub says all Parliament API data is under the Open Parliament Licence. Original note: https://interests-api.parliament.uk/ (readable, but it states no licence).
   - Look for a "Terms", "Licence" or "Copyright" link, or a licence field in its OpenAPI specification (linked from the page).
   - Find out: does the page or spec say the Open Parliament Licence covers this API? (The licence itself is now confirmed.) Are there rate limits?
4. ~~**Lords' interests.**~~ Done 11 December: `/api/LordsInterests/Register` in the Members API. Original note: https://members-api.parliament.uk/ (readable; no Lords interests endpoint listed on the front page).
   - Look in its OpenAPI specification for anything named "RegisteredInterests" or "Interests".
   - Find out: is there an API for the Register of Lords' Interests, or only a web page?
5. **Companies House reuse licence** (optional; we already use the API).
   - Look for "Terms and conditions" in the footer of https://developer.company-information.service.gov.uk/, and the gov.uk guidance page called "Companies House data products".
   - Find out: is the API data under the Open Government Licence, and what attribution does it ask for?
6. **Charity Commission bulk download** (optional; we use the API, which is OGL v3.0).
   - https://register-of-charities.charitycommission.gov.uk/en/register/full-register-download (exists; refused automated fetching).
   - Find out: is it also under OGL v3.0?

### Other
- ~~Install the command and add the donations export~~: done 11 December (95,142 rows in `~/.local/share/interlock/datasets/`). The download in `~/Downloads` can be deleted if not needed.
- Optional: ask the Electoral Commission what licence covers reuse of the donations register.

## 12 December 2026 · A local web app

`interlock app` opens one page in the browser for the whole project, so the review work no longer needs the terminal.

- **Overview:** counts, board members shared between your organisations, people on two or more boards now, money links largest first, and control links around your organisations.
- **Review:** name suggestions (runs `suggest` as a background job; tick the IDs that match, or "none of these"), organisations named in Parliament's registers (confirm or reject per organisation), possible duplicates (merge, or "not the same", which is remembered), and money links not yet reviewed.
- **Entity and link panels:** every link with its source, record, dates, licence and quote; confirm or reject a link; your own notes on an entity or a link.
- **Graph:** the existing viewer, inside the app. **Update data:** run `expand` with a depth, source and lookup limit, with progress. **History:** the audit log.
- New `notes` table: deleted with its entity or link and with the project; merges move notes. The audit log records that a note was written, not its text.
- Protections: 127.0.0.1 only, a random token in every path, the token again in a header for any change, Host and Origin checks, a script policy with no inline code, no request logging.
- `mentions` logic moved to its own module so the CLI and the app share it. Found and fixed: an unknown job type could leave a stuck "running" job that blocked the project.
- On the think-tanks project: the overview opens in 0.2 s; 352 duplicate suggestions, shown 50 at a time.
- 102 tests.
- Waiting on the user: the review queues are now in the app (Review tab).

## 12 December 2026 · App review pass

Reviewed every screen of `interlock app` at desktop and phone widths, on the think-tanks project, and fixed what got in the way:
- Phone: the entity panel opened below a long table and looked like nothing happened. It now covers the screen; tabs scroll sideways; columns that don't matter on a phone are hidden; no sideways scrolling.
- Entity panel: links grouped by kind ("Director of this · 110, 100 ended"), current first, ended ones folded away; register IDs named in words; notes moved below the links behind "Add a note". Focus moves to the panel; Escape closes it and returns focus.
- Review: each queue shows how many items are waiting; duplicates first. Duplicate pairs show which register each record comes from, not raw IDs. Money links get an amount column and Confirm and Reject on each row.
- History: lookups that found nothing are hidden by default (177 on this project); actions in words.
- Update data: labelled fields with a line of help each.
- Later: the app now uses the whole window. The 1,200 px cap is gone, and the header lines up with the content. The overview is a two-column dashboard of panels (shared board members and money on the left, control and people on many boards on the right), and each panel scrolls on its own. Duplicate pairs sit in a card grid, three across on a wide screen. Checked at 1920, 1280 and 390 px wide: nothing scrolls sideways and there are no page errors.

## 12 December 2026 · Missions and political descriptions

The user asked for a summary of each think tank's mission and its political leaning. Interlock doesn't decide anyone's leaning; it shows what sources say, with the quote.
- New `facts` table and an `interlock profile` command (also "Fetch profiles" in the app). Sources: the Charity Commission (the charity's own account of its activities, and its legal objects), Wikidata (description, political alignment P1387, political ideology P1142, website) and Wikipedia's opening paragraph (CC BY-SA 4.0, a new source; titles come from Wikidata sitelinks).
- Political terms in Wikipedia's paragraph ("centre-right", "free-market", "non-partisan" and so on) are stored with the sentence they came from. A capitalised "Conservative" in mid-sentence usually names a person's party, so it counts only as "mentions the Conservative Party", and only when the sentence says "Conservative Party".
- Think-tanks project: 521 facts for 129 of 131 organisations in 45 s. 108 have a mission text. **34 have a political description from a source**, and only 7 of those come from Wikidata's structured fields. The terms used most: conservative and liberal (5 each), "mentions the Conservative Party" (5), non-partisan and progressive (4 each), free-market, centre-right, cross-party and right-wing (3 each).
- The app shows "What it does" and "Political description" columns in Your organisations, with a filter, and an "About" section in each organisation's panel with sources, licences and quotes. It says that registered charities must not be party-political, and that finding no description isn't the same as being neutral.
- 106 tests.
- Later: **your own tags** on organisations, at the user's request. They're stored in their own `tags` table, never mixed with source facts, and shown as filled chips labelled "your tag" (source descriptions are outlined). In the app: add or remove them in the organisation's panel, with suggestions from tags you've used before; Your organisations has a "Your tags" column, a "+ tag" button on each row and a filter. On the command line: `interlock tag ORG TAG… [--remove]`. Each add and removal is in the history. Only organisations can be tagged: a political label on a person is special-category data. 108 tests.
