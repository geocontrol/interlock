"""Electoral Commission: donations to parties, MPs and other regulated donees.

Data: a CSV the user exports from the search site's "Export CSV" option
(search.electoralcommission.org.uk). Interlock doesn't fetch from the site; the user adds
the export with `interlock dataset add electoral-commission <file>`, which keeps a local copy
without the Postcode column (not needed, and personal data for individual donors).
Licence: not stated on the search site (checked by the user, 11 December 2026); recorded as
to confirm. The register is published under the Political Parties, Elections and
Referendums Act 2000.

Identifier schemes:
  ec-donor   the Commission's DonorId. One name per ID, but one donor can have several IDs:
             pick them together in `resolve` ("1,3") when you can see they're the same.
  ec-entity  RegulatedEntityId: the party, MP, members' association or campaigner receiving.

Each donor-recipient pair becomes one claim summarising its donations (count, total, first
and last dates, and the first few ECRefs). A donor's company number, where given, links it
to Companies House by ID.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from ..model import Candidate, FoundClaim, Ref
from .base import rank_candidates

LICENCE = "Electoral Commission register of donations (licence to confirm)"
SITE = "https://search.electoralcommission.org.uk/"
TOP_DONORS = 100  # expanding a party keeps its largest donors by total value
REQUIRED = {"ECRef", "DonorId", "DonorName", "DonorStatus", "RegulatedEntityId",
            "RegulatedEntityName", "RegulatedEntityType", "Value"}
DROP_COLUMNS = {"Postcode"}
PERSON_STATUSES = {"individual"}
PERSON_DONEES = ("mp - ", "msp - ", "ms - ", "mla - ", "mep - ", "member of", "candidate",
                 "leadership candidate", "mayor", "councillor")


def check_header(fields: list[str] | None) -> None:
    missing = REQUIRED - set(fields or [])
    if missing:
        raise ValueError("This doesn't look like an Electoral Commission donations export; "
                         f"missing columns: {', '.join(sorted(missing))}")


def copy_minimised(src: Path, dest: Path) -> int:
    """Copy an export without the columns we don't keep. Returns the row count."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(src, newline="", encoding="utf-8-sig") as f, open(dest, "w", newline="", encoding="utf-8") as g:
        reader = csv.DictReader(f)
        check_header(reader.fieldnames)
        keep = [c for c in reader.fieldnames if c not in DROP_COLUMNS]
        w = csv.DictWriter(g, fieldnames=keep, extrasaction="ignore")
        w.writeheader()
        n = 0
        for row in reader:
            w.writerow(row)
            n += 1
    return n


def money(value: str) -> float:
    try:
        return float(value.replace("£", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def iso(date: str) -> str | None:
    try:
        return datetime.strptime(date.strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def _company_number(reg: str) -> str:
    reg = reg.strip().upper().replace(" ", "")
    return reg.zfill(8) if reg.isdigit() else reg


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold().replace("&", " and ").replace("'", "")))


class ElectoralCommission:
    name = "electoral-commission"
    schemes = ("ec-donor", "ec-entity")
    # Also looked up when expanding a company: its number may appear in the register as a donor.
    follows = ("ch-company",)
    licence = LICENCE

    def __init__(self, path: Path, top_donors: int = TOP_DONORS):
        self.path = path
        self.top_donors = top_donors
        self.warnings: list[str] = []
        self._rows: list[dict] | None = None

    # ---- loading -----------------------------------------------------
    @property
    def rows(self) -> list[dict]:
        if self._rows is None:
            with open(self.path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                check_header(reader.fieldnames)
                self._rows = [r for r in reader if r.get("DonationAction", "") not in ("Returned", "Forfeited")]
            self._by_donor = defaultdict(list)
            self._by_entity = defaultdict(list)
            self._by_company: dict[str, set[str]] = defaultdict(set)
            for r in self._rows:
                if r["DonorId"]:
                    self._by_donor[r["DonorId"]].append(r)
                    if r["DonorStatus"].lower() == "company" and r.get("CompanyRegistrationNumber", "").strip():
                        self._by_company[_company_number(r["CompanyRegistrationNumber"])].add(r["DonorId"])
                self._by_entity[r["RegulatedEntityId"]].append(r)
        return self._rows

    def _entity_type(self, r: dict) -> str:
        donee = (r.get("RegulatedDoneeType") or "").lower()
        return "person" if donee.startswith(PERSON_DONEES) else "org"

    def _donor_ref(self, r: dict) -> Ref:
        status = r["DonorStatus"]
        return Ref("ec-donor", r["DonorId"], r["DonorName"].strip(),
                   "person" if status.lower() in PERSON_STATUSES else "org", f"donor ({status})")

    def _entity_ref(self, r: dict) -> Ref:
        kind = r.get("RegulatedDoneeType") or r["RegulatedEntityType"]
        return Ref("ec-entity", r["RegulatedEntityId"], r["RegulatedEntityName"].strip(),
                   self._entity_type(r), kind)

    @staticmethod
    def _summary(rows: list[dict]) -> str:
        total = sum(money(r["Value"]) for r in rows)
        years = sorted({(iso(r.get("AcceptedDate", "")) or iso(r.get("ReceivedDate", "")) or "")[:4]
                        for r in rows} - {""})
        span = f", {years[0]}–{years[-1]}" if years else ""
        return f"{len(rows)} donation{'s' if len(rows) != 1 else ''}, £{total:,.0f}{span}"

    # ---- search ------------------------------------------------------
    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        self.rows  # load
        words = _words(name)  # whole words, so "Tate" doesn't find "Estate"
        if not words:
            return []
        refs: list[tuple[Ref, int]] = []
        if type in ("person", "unknown", "org"):
            for did, rows in self._by_donor.items():
                if words <= _words(rows[0]["DonorName"]):
                    base = self._donor_ref(rows[0])
                    refs.append((Ref(base.scheme, base.value, base.label, base.type,
                                     f"{base.description}, {self._summary(rows)}"), len(rows)))
        for eid, rows in self._by_entity.items():
            if words <= _words(rows[0]["RegulatedEntityName"]):
                base = self._entity_ref(rows[0])
                refs.append((Ref(base.scheme, base.value, base.label, base.type,
                                 f"receives donations: {base.description}, {self._summary(rows)}"), len(rows)))
        # Exact names first, then the most donations; cap the list at 20.
        refs.sort(key=lambda x: (x[0].label.lower() != name.lower(), -x[1]))
        return rank_candidates([r for r, _ in refs[:20]], type, hint)

    # ---- links -------------------------------------------------------
    def same_as(self, ref: Ref) -> list[Ref]:
        self.rows
        if ref.scheme == "ch-company":
            # Donor IDs whose donations give this company number: a match by ID, not by name.
            ids = self._by_company.get(_company_number(ref.value), set())
            return [Ref("ec-donor", d, self._by_donor[d][0]["DonorName"].strip(), "org",
                        "donor ID from the Electoral Commission register, by company number")
                    for d in sorted(ids)]
        if ref.scheme != "ec-donor":
            return []
        numbers = {_company_number(r["CompanyRegistrationNumber"])
                   for r in self._by_donor.get(ref.value, [])
                   if r.get("CompanyRegistrationNumber", "").strip() and r["DonorStatus"].lower() == "company"}
        return [Ref("ch-company", n, ref.label, "org", "company number from the Electoral Commission register")
                for n in sorted(numbers)]

    def links(self, ref: Ref) -> list[FoundClaim]:
        self.warnings = []
        self.rows
        if ref.scheme == "ch-company":
            return []  # same_as gives the donor IDs; their donations are fetched as ec-donor
        if ref.scheme == "ec-donor":
            pairs = defaultdict(list)
            for r in self._by_donor.get(ref.value, []):
                pairs[r["RegulatedEntityId"]].append(r)
        elif ref.scheme == "ec-entity":
            pairs = defaultdict(list)
            for r in self._by_entity.get(ref.value, []):
                if r["DonorId"]:
                    pairs[r["DonorId"]].append(r)
            if len(pairs) > self.top_donors:
                self.warnings.append(f"{len(pairs)} donors; kept the {self.top_donors} largest by total value")
                ranked = sorted(pairs.items(), key=lambda kv: -sum(money(r["Value"]) for r in kv[1]))
                pairs = dict(ranked[:self.top_donors])
        else:
            return []
        out = []
        for _, rows in pairs.items():
            donor, entity = self._donor_ref(rows[0]), self._entity_ref(rows[0])
            dates = sorted(d for d in (iso(r.get("AcceptedDate", "")) or iso(r.get("ReceivedDate", "")) for r in rows) if d)
            refs = [r["ECRef"] for r in rows]
            kinds = sorted({r["DonationType"] for r in rows if r.get("DonationType")})
            out.append(FoundClaim(
                subject=donor, predicate="donated_to", object=entity, source=self.name,
                record_id=f"ec/{donor.value}/{entity.value}", licence=LICENCE, url=SITE,
                confidence="high", start=dates[0] if dates else None, end=dates[-1] if dates else None,
                quote=f"{self._summary(rows)} ({', '.join(kinds)}); ECRefs {', '.join(refs[:5])}"
                      + (" …" if len(refs) > 5 else ""),
                extra={"ecrefs": refs},
            ))
        return out
