# Interlock: project rules

These come first. The general service rules follow below.

## What this is
- **Interlock researches real people by name.** Its working data is personal data about living people, and its outputs (graphs, the viewer, exports) are research working material for the user, not something to publish.
- Never build features that publish or host project data (public viewers, share links, uploads to online services) without the user asking and a DPIA in place. Docs and UI say plainly that results are personal data and that links are leads to verify.

## Data stays out of this repo
- **This repo is public.** Never commit real personal data. That means no corpora, extracted people or organisations, graphs, caches or exports about real people. Fixtures and tests use **synthetic** people and organisations (for example "Person A", "Example Holdings Ltd").
- Working data lives outside the repo, by default in `~/.local/share/interlock/<project>/`. The repo's `.gitignore` also blocks `workspace/`, `corpora/`, `*.db` and `.env`.
- Live lookups to Wikidata or public registers are fine in code and in manual runs. Their results are not committed.
- Use roles, not names, in docs, commits, issues and logs.

## Confidential corpora
- Every corpus has a **model policy**: `local-only` (no text leaves the machine; local models only) or `claude-allowed`. The default is `local-only`.
- Corpora under NDA (for example the Media Hack Day dataset) are always `local-only` unless the data owner agrees otherwise in writing.

## Sources and licences
- **No scraping of other sites.** Use APIs, bulk downloads and documents the user supplies.
- **Every claim carries provenance:** source, retrieved date, quote or record ID, licence, and confidence. A claim without a source is not stored.
- Record each source's licence in `docs/sources.md` before using it. Respect non-commercial and share-alike terms.

## People
- Profiling living people needs a lawful basis (legitimate interests or the journalism exemption). Write a DPIA before any real data goes into a hosted version.
- A human confirms entity merges ("is this the same person?") before they are treated as fact.

---

# Rules for building and designing a digital service

These rules apply to every service in this repo or workspace. They come from the baseline application design (`~/TPM/baseline-design/baseline-application-design.md`), which explains how to meet each one. A prototype may defer a feature, but it must not be **designed out**. If a rule isn't met yet, the gap is written down in the project's README under "Status against the service rules". It must not be left implicit.

The default periods below are starting points. Each service confirms its own periods, with a reason, in its retention schedule.

---

## 1. Data retention

Every service keeps a **retention schedule** at `docs/retention.md`. Each data store (table, file store, log, backup, archive) gets one row with: what it holds, whether it contains personal data, the lawful basis, the retention period, what happens at the end (delete, anonymise or archive), and the job that does it. A new table or file store isn't finished until it has a row. This is how we meet UK GDPR's storage-limitation principle.

### 1.1 Automated hard deletes
- Data past its retention period is **permanently deleted by a scheduled job** (daily by default), not by someone remembering to do it.
- Soft delete (a `deleted_at` flag) is allowed only as a short grace period for undo, **30 days by default**, after which the hard-delete job removes the row.
- A delete covers everything derived from the record: child rows, uploaded files, search indexes, caches and exports. Backups age out on their own expiry and are never restored into live use without re-applying deletions.
- Delete jobs can be run twice safely, they log **counts, not content**, and they have tests.

### 1.2 System and audit log pruning
- **Application and system logs:** kept 30 days by default, then pruned automatically.
- **Security and audit logs** (see 2.1): kept 12 months by default, or longer where a regulator or contract requires it. Pruning is automatic, and every pruning run is itself recorded.
- Logs never contain passwords, tokens, session IDs, API keys or full payment details. Personal data in logs is kept to a minimum: use user IDs, not names or email addresses.

### 1.3 Unused media and temp file cleanup
- Every stored file is referenced by a database row that names its owner. Files with no reference ("orphans") are deleted by a sweep job after a **24-hour grace period**.
- Uploads that are never attached to a record (an abandoned form, say) expire after 24 hours.
- Temporary files are deleted when the request or job finishes, and an **hourly sweep** clears anything left behind.
- Deleting a record deletes its files. Resetting demo data clears the file store too.

### 1.4 Regulatory data masking (UK GDPR / EU GDPR / CCPA)
- Every field holding personal data is **classified** in the retention schedule as personal, special category (health, ethnicity, religion and so on, which needs extra care) or sensitive (financial, safeguarding).
- **Real personal data is never used in development, test or demo environments.** Use synthetic data, or data that has been irreversibly masked.
- Screens and exports **show masked values by default** where the full value isn't needed (for example `j***@example.org`, `•••• 4821`). Showing the full value is a deliberate, permission-checked action, and it is recorded in the audit log.
- Analytics and reporting use pseudonymised IDs, never names or contact details.
- **Data subject rights** must work from day one:
  - **Access and export:** a person can get a copy of their data in a usable format.
  - **Correction:** a person can have their data corrected.
  - **Erasure:** the record is hard-deleted, or irreversibly anonymised where an audit record has to remain. Backups are kept out of use until they expire.
  - **CCPA:** where it applies, the rights to know and to delete are covered above. We do not sell or share personal data, and we say so.
- Requests are handled within the legal deadline (one month under UK GDPR) and recorded in the audit log.

### 1.5 Cold storage archiving
- Records that are no longer in active use but are still within their retention period move to an **archive**: cheaper storage, encrypted, read-only, open only to named roles. Every access is recorded in the audit log.
- The archive has its own expiry, and the hard-delete job applies to it as well.
- The restore process is documented and has been **tested at least once**. An untested archive is no better than an untested backup.

---

## 2. Account and security features (built in, not added later)

### 2.1 Audit logs: who changed what, and when
- Every create, update and delete of business data writes an audit entry **in the same database transaction** as the change, so neither can happen without the other.
- Each entry records:
  - **Who:** user ID, role, and who they were acting for, if anyone.
  - **What:** the action, the record type and ID, and a field-by-field before and after, with sensitive values masked.
  - **When:** a UTC timestamp.
  - **Where from:** IP address and device or session ID.
  - **Outcome:** whether it succeeded or failed.
- Sign-ins, sign-outs, permission changes, exports, unmasking of data, deletions and data subject requests are audited too.
- The audit log is **append-only**. No user can edit or delete entries, and only pruning (1.2) removes them. Admins can view and filter it.
- **Prototypes without sign-in** (for example a "view as" role switcher) still write audit entries, recording the demo role as the person who made the change.

### 2.2 Login alerts: email on sign-in from a new device
- Recognised devices are kept in a device registry for each user, using a long-lived device cookie plus a hashed device fingerprint.
- When someone signs in from an **unrecognised device**, the service emails the user with the time, the device, the browser and an approximate location. The email includes a **"This wasn't me"** link that signs the account out everywhere and starts a password reset.
- **For early demos this may be switched off** with a config flag (`LOGIN_ALERTS_ENABLED=false`). The device registry and the login event must still be designed and recorded, so the alert can be turned on without changing the database. Emails are sent through an abstracted notification service, never directly from a request handler.

### 2.3 Session timeouts: sign people out when they've been idle
- **Idle timeout:** 30 minutes by default, 15 minutes for admin roles.
- **Absolute timeout:** 12 hours, after which the person must sign in again whatever their activity.
- Two minutes before an idle timeout, show a warning with a **"Stay signed in"** button.
- Timeouts are **enforced on the server**, not only in the browser. Sessions are stored on the server and can be revoked, and "sign out of all devices" works.

### 2.4 Activity history: people can see their own recent sign-ins
- Each user can see their **own** sign-in history: time, device and browser, approximate location, and whether it succeeded or failed. The last 90 days is the default, in line with the retention schedule.
- Each user can see their **active sessions** and sign out any of them.
- Anything unusual, such as failed attempts or new devices, is highlighted. This uses the same events as the audit log (2.1) and the device registry (2.2). There is no separate store.

---

## How to apply these rules
- **Designing a feature:** say which rules it touches, such as new personal data, files, logs or account actions, and make sure the design meets them.
- **Building:** a table or file store isn't finished without its retention row, audit entries and clean-up path.
- **Reviewing:** check new code against sections 1 and 2. A missing audit entry or retention rule is a bug, not a nice-to-have.
- **Prototypes:** gaps are allowed but must be written down in the README's "Status against the service rules" section.

---

## After every round of work
0. **Interlock:** add a dated entry to `docs/notes.md` (findings, numbers, what's waiting on the user; no names of real people). Update the project report page: its source is `~/TPM/interlock-report/index.html` (outside this repo), republished to the private artifact "Interlock project report".
1. Commit the work, then `git push` if the repo has a remote. If the repo is public, nothing private goes in: no real personal data, no names of people who haven't agreed (use roles), and no secrets.
2. Add a timestamped entry to `LOG.md` if this project keeps one (see the `progress-log` skill). Use the real clock time from `date +%H:%M`.
3. Update the README "Status against the service rules" section if anything changed.
