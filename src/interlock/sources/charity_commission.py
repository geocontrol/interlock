"""Charity Commission for England and Wales: charities, their trustees, and the other
charities each trustee sits on.

Access: Register of Charities API (api.charitycommission.gov.uk/register/api), key sent
in the Ocp-Apim-Subscription-Key header. Account and key from the Developer Hub.
Licence: Open Government Licence v3.0 (Developer Hub terms v1.0, March 2021, checked
11 December 2026). Acknowledge the source; don't use the Commission's logos; keep keys
out of the source tree; personal data is subject to UK GDPR.

Identifier schemes:
  cc-charity  registered charity number, with "-<suffix>" for linked charities (e.g.
              1234567 for the main charity, 1234567-1 for a linked one)
  cc-trustee  the register's trustee ID. It is the same across charities, so links
              between boards are followed by ID, never by name.

What the register can't do:
  - There's no search by trustee name: people are reached through their charities.
  - Exempt charities (most national museums and many universities) aren't on the register.
    Their boards come from other sources.

Responses checked against the live API on 11 December 2026:
  /searchCharityName/{name}                      -> list of charities (404 if none)
  /allcharitydetailsV2/{number}/{suffix}         -> details, incl. charity_co_reg_number
  /charitytrusteeinformationV2/{number}/{suffix} -> one row per trustee and other charity
                                                    they're a trustee of (None if none)
"""

from __future__ import annotations

import re
from urllib.parse import quote

from ..model import Candidate, FoundClaim, Ref
from .base import Http, NotFound, rank_candidates

API = "https://api.charitycommission.gov.uk/register/api"
SITE = "https://register-of-charities.charitycommission.gov.uk/charity-search/-/charity-details"
LICENCE = "OGL-3.0 (Charity Commission for England and Wales)"
MIN_INTERVAL = 0.25
STATUS = {"R": "registered", "RM": "removed"}
ORG_WORDS = re.compile(r"\b(limited|ltd|plc|llp|trustees?|company|council|corporation|"
                       r"trust|foundation|society|association|university|college|bank)\b", re.I)


def charity_id(number, suffix=0) -> str:
    return f"{number}" if not suffix else f"{number}-{suffix}"


def split_id(value: str) -> tuple[str, str]:
    number, _, suffix = value.partition("-")
    return number, suffix or "0"


def _date(value: str | None) -> str | None:
    return value[:10] if value else None


def _company_number(reg: str) -> str:
    reg = reg.strip().upper().replace(" ", "")
    return reg.zfill(8) if reg.isdigit() else reg


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold().replace("&", " and ").replace("'", "")))


class CharityCommission:
    name = "charity-commission"
    schemes = ("cc-charity", "cc-trustee")
    licence = LICENCE

    def __init__(self, http: Http):
        self.http = http
        self.warnings: list[str] = []

    def _get(self, path: str):
        return self.http.get_json(API + path)

    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        if type == "person":
            return []  # the register can't be searched by trustee name
        try:
            rows = self._get(f"/searchCharityName/{quote(name, safe='')}")
        except NotFound:
            return []
        # The register matches inside words ("Tate" finds "estate"), so keep only names
        # that hold every searched word as a whole word.
        wanted = _words(name)
        refs = []
        for r in rows or []:
            if not wanted <= _words(r.get("charity_name", "")):
                continue
            status = STATUS.get(r.get("reg_status"), r.get("reg_status") or "")
            when = (f"removed {_date(r.get('date_of_removal'))}" if r.get("date_of_removal")
                    else f"registered {_date(r.get('date_of_registration'))}")
            linked = " (linked charity)" if r.get("group_subsid_suffix") else ""
            refs.append(Ref("cc-charity", charity_id(r["reg_charity_number"], r.get("group_subsid_suffix")),
                            r.get("charity_name", ""), "org", f"charity, {status}, {when}{linked}"))
        return rank_candidates(refs, type, hint)

    def _details(self, value: str) -> dict:
        number, suffix = split_id(value)
        return self._get(f"/allcharitydetailsV2/{number}/{suffix}")

    def profile(self, value: str) -> list:
        """The charity's own account of its activities, its legal objects, and its website."""
        from ..profile import Fact
        number, suffix = split_id(value)
        url = f"{SITE}/{number}"
        out = []
        try:
            ov = self._get(f"/charityoverview/{number}/{suffix}") or {}
        except NotFound:
            ov = {}
        if isinstance(ov, list):
            ov = ov[0] if ov else {}
        if ov.get("activities"):
            out.append(Fact("activities", ov["activities"].strip(), f"{value}/overview", LICENCE, url))
        try:
            gd = self._get(f"/charitygoverningdocument/{number}/{suffix}") or {}
        except NotFound:
            gd = {}
        if isinstance(gd, list):
            gd = gd[0] if gd else {}
        if gd.get("charitable_objects"):
            out.append(Fact("objects", gd["charitable_objects"].strip(), f"{value}/governing-document", LICENCE, url))
        try:
            web = (self._details(value) or {}).get("web")
        except NotFound:
            web = None
        if web:
            out.append(Fact("website", web.strip(), f"{value}/details", LICENCE, url))
        return out

    def same_as(self, ref: Ref) -> list[Ref]:
        """The charity's company number, as recorded on the register."""
        if ref.scheme != "cc-charity":
            return []
        try:
            d = self._details(ref.value)
        except NotFound:
            return []
        reg = d.get("charity_co_reg_number")
        if not reg:
            return []
        return [Ref("ch-company", _company_number(reg), d.get("charity_name", ref.label), "org",
                    "company number from the Charity Commission register")]

    def links(self, ref: Ref) -> list[FoundClaim]:
        self.warnings = []
        if ref.scheme != "cc-charity":
            return []  # trustees are reached through their charities
        try:
            details = self._details(ref.value)
        except NotFound:
            self.warnings.append(f"charity {ref.value} not found")
            return []
        number, suffix = split_id(ref.value)
        try:
            rows = self._get(f"/charitytrusteeinformationV2/{number}/{suffix}") or []
        except NotFound:
            rows = []
        org_no = details.get("organisation_number")
        charity = Ref("cc-charity", ref.value, details.get("charity_name", ref.label), "org")
        url = f"{SITE}/{org_no}/trustees" if org_no else SITE

        out: list[FoundClaim] = []
        seen_trustees: set[int] = set()
        for r in rows:
            tid = r.get("trustee_id")
            if tid is None:
                continue
            name = (r.get("name") or "").strip()
            trustee = Ref("cc-trustee", str(tid), name, "org" if ORG_WORDS.search(name) else "person")
            if tid not in seen_trustees:
                seen_trustees.add(tid)
                start = _date(r.get("date_of_appointment"))
                out.append(FoundClaim(
                    subject=trustee, predicate="trustee_of", object=charity, source=self.name,
                    record_id=f"trustee/{tid}/{ref.value}", licence=LICENCE, url=url,
                    confidence="high", start=start,
                ))
                if r.get("is_chair"):
                    out.append(FoundClaim(
                        subject=trustee, predicate="chair_of", object=charity, source=self.name,
                        record_id=f"chair/{tid}/{ref.value}", licence=LICENCE, url=url,
                        confidence="high", start=start,
                    ))
            other_no = r.get("reg_charity_number")
            if other_no and str(other_no) != number:
                other = Ref("cc-charity", charity_id(other_no), r.get("charity_name") or str(other_no), "org")
                out.append(FoundClaim(
                    subject=trustee, predicate="trustee_of", object=other, source=self.name,
                    record_id=f"trustee/{tid}/{other.value}", licence=LICENCE,
                    url=f"{SITE}/{r['organisation_number']}/trustees" if r.get("organisation_number") else url,
                    confidence="high",
                ))
        return out
