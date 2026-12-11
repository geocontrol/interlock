"""Companies House (UK): officers, appointments and people with significant control.

Access: free REST API; the key is sent as the HTTP Basic username with a blank password.
Rate limit: 600 requests per 5 minutes per application. We keep at least 0.6 s between
requests (at most 500 per 5 minutes) and back off on 429.
Licence: pages say "© Crown copyright"; the reuse licence is not named on them, so it's
recorded as to confirm (docs/sources.md, checked 11 December 2026).

Identifier schemes:
  ch-company  company number, e.g. 01234567 or SC123456
  ch-officer  officer ID from /officers/{id}/appointments. One person can have several
              officer IDs; they're never merged here: a person confirms with `merge`.
  ch-psc      a person-with-significant-control entry. Unique to one company: the register
              gives individuals no ID that works across companies.
"""

from __future__ import annotations

import re

from ..model import Candidate, FoundClaim, Ref
from .base import Http, NotFound, rank_candidates

API = "https://api.company-information.service.gov.uk"
SITE = "https://find-and-update.company-information.service.gov.uk"
LICENCE = "Crown copyright (Companies House; licence to confirm)"
MIN_INTERVAL = 0.6
PAGE = 100
MAX_PAGES = 5

ROLE_PREDICATES = {
    "director": "director_of",
    "corporate-director": "director_of",
    "nominee-director": "director_of",
    "corporate-nominee-director": "director_of",
    "secretary": "secretary_of",
    "corporate-secretary": "secretary_of",
    "nominee-secretary": "secretary_of",
    "corporate-nominee-secretary": "secretary_of",
    "llp-member": "member_of",
    "llp-designated-member": "member_of",
    "corporate-llp-member": "member_of",
    "corporate-llp-designated-member": "member_of",
    "member-of-a-management-organ": "director_of",
    "member-of-a-supervisory-organ": "board_member_of",
    "member-of-an-administrative-organ": "board_member_of",
}

OFFICER_ID = re.compile(r"/officers/([^/]+)/appointments")


def predicate_for(role: str) -> str:
    return ROLE_PREDICATES.get(role, role.replace("corporate-", "").replace("-", "_") + "_of")


def display_name(name: str) -> str:
    """'SURNAME, Forenames' -> 'Forenames Surname'. Company names are left alone."""
    if "," not in name:
        return name
    surname, _, rest = name.partition(",")
    surname = surname.strip()
    if surname.isupper():
        surname = surname.title()
    rest = rest.strip()
    return f"{rest} {surname}".strip() if rest else surname


def _officer_id(links: dict | None) -> str | None:
    """Officer ID from a search result (links.self) or a company officer
    (links.officer.appointments)."""
    if not links:
        return None
    paths = [links.get("self") or ""]
    officer = links.get("officer")
    if isinstance(officer, dict):
        paths += [v for v in officer.values() if isinstance(v, str)]
    for p in paths:
        m = OFFICER_ID.search(p)
        if m:
            return m.group(1)
    return None


def _company_number(reg: str) -> str:
    reg = reg.strip().upper().replace(" ", "")
    return reg.zfill(8) if reg.isdigit() else reg


class CompaniesHouse:
    name = "companies-house"
    schemes = ("ch-company", "ch-officer", "ch-psc")
    licence = LICENCE

    def __init__(self, http: Http):
        self.http = http
        self.warnings: list[str] = []

    def _get(self, path: str, **params) -> dict:
        return self.http.get_json(API + path, params=params or None)

    def _pages(self, path: str, page_size: int = PAGE) -> list[dict]:
        items: list[dict] = []
        start = 0
        for _ in range(MAX_PAGES):
            data = self._get(path, items_per_page=page_size, start_index=start)
            batch = data.get("items", []) or []
            items.extend(batch)
            total = data.get("total_results", data.get("active_count", len(items)))
            start += len(batch)
            if not batch or start >= (total or 0):
                return items
        self.warnings.append(f"{path}: stopped after {len(items)} items")
        return items

    # ---- search ------------------------------------------------------
    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        refs: list[Ref] = []
        if type in ("person", "unknown"):
            for it in self._get("/search/officers", q=name, items_per_page=20).get("items", []):
                oid = _officer_id(it.get("links"))
                if oid:
                    refs.append(Ref("ch-officer", oid, display_name(it.get("title", oid)), "person",
                                    it.get("description", "")))
        if type in ("org", "unknown"):
            for it in self._get("/search/companies", q=name, items_per_page=20).get("items", []):
                number = it.get("company_number")
                if number:
                    desc = ", ".join(x for x in (it.get("company_status"),
                                                 it.get("description"),
                                                 it.get("address_snippet")) if x)
                    refs.append(Ref("ch-company", number, it.get("title", number), "org", desc))
        return rank_candidates(refs, type, hint)

    # ---- links -------------------------------------------------------
    def links(self, ref: Ref) -> list[FoundClaim]:
        self.warnings = []
        if ref.scheme == "ch-officer":
            return self._officer_links(ref)
        if ref.scheme == "ch-company":
            return self._company_links(ref)
        return []  # ch-psc entries have nothing further to fetch

    def _officer_links(self, ref: Ref) -> list[FoundClaim]:
        oid = ref.value
        try:
            items = self._pages(f"/officers/{oid}/appointments", page_size=50)
        except NotFound:
            self.warnings.append(f"officer {oid} not found")
            return []
        out = []
        for it in items:
            to = it.get("appointed_to", {}) or {}
            number = to.get("company_number")
            if not number:
                continue
            role = it.get("officer_role", "officer")
            company = Ref("ch-company", number, to.get("company_name", number), "org",
                          to.get("company_status", ""))
            out.append(self._claim(ref, role, company, it, oid))
        return out

    def _company_links(self, ref: Ref) -> list[FoundClaim]:
        number = ref.value
        try:
            profile = self._get(f"/company/{number}")
        except NotFound:
            self.warnings.append(f"company {number} not found")
            return []
        company = Ref("ch-company", number, profile.get("company_name", ref.label), "org",
                      profile.get("company_status", ""))
        out = []
        try:
            officers = self._pages(f"/company/{number}/officers")
        except NotFound:
            officers = []
        for it in officers:
            oid = _officer_id(it.get("links"))
            if not oid:
                continue
            role = it.get("officer_role", "officer")
            officer = Ref("ch-officer", oid, display_name(it.get("name", oid)),
                          "org" if role.startswith("corporate-") else "person")
            out.append(self._claim(officer, role, company, it, oid))
        try:
            pscs = self._pages(f"/company/{number}/persons-with-significant-control")
        except NotFound:
            pscs = []
        for it in pscs:
            claim = self._psc_claim(company, it)
            if claim:
                out.append(claim)
        return out

    def _claim(self, officer: Ref, role: str, company: Ref, it: dict, oid: str) -> FoundClaim:
        appointed = it.get("appointed_on") or it.get("appointed_before")
        return FoundClaim(
            subject=officer, predicate=predicate_for(role), object=company,
            source=self.name,
            record_id=f"officer/{oid}/{company.value}/{role}/{appointed or 'unknown'}",
            licence=LICENCE,
            url=f"{SITE}/officers/{oid}/appointments",
            confidence="high",
            start=appointed, end=it.get("resigned_on"),
            extra={"role": role},
        )

    def _psc_claim(self, company: Ref, it: dict) -> FoundClaim | None:
        kind = it.get("kind", "")
        if "statement" in kind or "exemption" in kind:
            return None  # "no PSC" statements and exemptions name nobody
        self_link = (it.get("links") or {}).get("self", "")
        psc_id = self_link.rsplit("/", 1)[-1] if self_link else None
        if not psc_id:
            return None
        ident = it.get("identification") or {}
        reg = ident.get("registration_number")
        place = (ident.get("place_registered") or "") + " " + (ident.get("country_registered") or "")
        is_uk_company = (kind.startswith("corporate-entity") and reg
                         and re.search(r"companies house|england|wales|scotland|united kingdom|uk",
                                       place, re.I))
        if is_uk_company:
            controller = Ref("ch-company", _company_number(reg), it.get("name", reg), "org")
        else:
            controller = Ref("ch-psc", f"{company.value}/{psc_id}", display_name(it.get("name", psc_id)),
                             "person" if kind.startswith("individual") else "org",
                             f"PSC of {company.label}")
        natures = it.get("natures_of_control") or []
        return FoundClaim(
            subject=controller, predicate="has_significant_control_over", object=company,
            source=self.name, record_id=f"psc/{company.value}/{psc_id}", licence=LICENCE,
            url=f"{SITE}/company/{company.value}/persons-with-significant-control",
            confidence="high", start=it.get("notified_on"), end=it.get("ceased_on"),
            quote="; ".join(natures) or None, extra={"kind": kind},
        )
