"""UK Parliament: MPs and peers, their parties, and their registers of interests.

APIs (no key):
  Members API  members-api.parliament.uk   search, member details, Lords register of interests
  Interests    interests-api.parliament.uk  Commons Register of Members' Financial Interests
Licence: Open Parliament Licence v3.0. The developer hub says "All data is made available
under the Open Parliament Licence". Attribution: "Contains Parliamentary information licensed
under the Open Parliament Licence v3.0." The licence excludes personal data, so names are
processed under UK GDPR (see licences.py). No rate limits are stated; we space requests out.

Identifier schemes:
  parl-member  Members API member ID (MPs and peers, current and former)
  parl-party   Members API party ID
  parl-text    a payer, donor or organisation named in one member's register with no ID of
               its own: "<member id>/<normalised name>". The same name in two members'
               registers is two entities; `interlock duplicates` suggests matches.

What's taken from the Commons register: employers and payers, donors (with Companies House
numbers where the register gives one), gifts and hospitality, visits, shareholdings and
miscellaneous interests. Left out: family members (private individuals) and land and property.
The Lords register is free text, so roles and organisations are parsed from it and marked
low confidence, with the original text kept as the quote.
"""

from __future__ import annotations

import re

from ..model import Candidate, FoundClaim, Ref
from .base import Http, NotFound, SourceError, rank_candidates

MEMBERS = "https://members-api.parliament.uk/api"
INTERESTS = "https://interests-api.parliament.uk/api/v1"
SITE = "https://members.parliament.uk/member"
LICENCE = "OPL-3.0 (Open Parliament Licence v3.0)"
MIN_INTERVAL = 0.3
MAX_PAGES = 10
HOUSES = {1: "Commons", 2: "Lords"}

# Commons interests whose fields name someone else. Anything else (land, family) is skipped.
SKIP_FIELDS = {"PersonName"}  # family member categories

ROLE_WORDS = [
    (r"\bchair|\bchairman|\bchairwoman|\bchairperson", "chair_of"),
    (r"\btrustee", "trustee_of"),
    (r"\bdirector\b|\bboard member|\bnon-executive", "director_of"),
    (r"\bgovernor", "board_member_of"),
    (r"\bpresident|\bvice-president|\bvice president", "president_of"),
    (r"\bpatron", "patron_of"),
    (r"\badvis[eo]r|\badvisory|\bconsultan", "adviser_to"),
    (r"\bpartner\b", "partner_in"),
    (r"\bmember\b|\bfellow\b", "member_of"),
    (r"\bemploy|\bcolumnist|\bwriter|\bpresenter|\bbroadcast|\blectur|\bprofessor|\bteach", "paid_by"),
]
ROLE_RE = re.compile(r"^(?P<role>.{2,60}?)\s+(?:of|at|for|to)\s+(?P<org>.+)$", re.I)


def norm(name: str) -> str:
    """Lower-case name without punctuation or company suffixes, for keys and matching."""
    s = re.sub(r"[^a-z0-9& ]+", " ", name.lower())
    s = re.sub(r"\b(the|ltd|limited|plc|llp|inc|co|company|uk)\b", " ", s)
    return " ".join(s.split())


COMMONS_NAME_COLUMNS = ("PayerName", "DonorName", "DonorCompanyName", "OrganisationName")


def name_matches(key: str, text: str, free_text: bool = False) -> bool:
    """Does normalised `text` name the organisation with normalised name `key`?
    A one-word name must be the whole field (so "Reform" doesn't match "Reform UK");
    in free text (Lords entries) a one-word name must stand alone as a word."""
    if not key or not text:
        return False
    if text == key:
        return True
    if len(key.split()) < 2 and not free_text:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", text) is not None


def predicate_for_role(role: str) -> str:
    for pattern, predicate in ROLE_WORDS:
        if re.search(pattern, role, re.I):
            return predicate
    return "interest_in"


def parse_lords_interest(text: str, category: str) -> tuple[str, str] | None:
    """(predicate, organisation) from free text like 'Director, Example Ltd (retail)'.

    Returns None where no organisation can be picked out.
    """
    text = re.sub(r"\s+", " ", text or "").strip().rstrip(";.")
    if not text or text.lower() in ("nil", "none"):
        return None
    body = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()  # drop a trailing note
    if "shareholding" in category.lower() or re.match(r"(shareholding|shares|holding)s? in\s", body, re.I):
        org = re.sub(r"^(shareholding|shares|holding)s? in\s+", "", body, flags=re.I)
        org = org.split(",")[0].strip()
        return ("shareholder_of", org) if len(org) > 1 else None
    if "," in body:
        role, org = (x.strip() for x in body.split(",", 1))
    else:
        m = ROLE_RE.match(body)
        if not m:
            return None
        role, org = m.group("role"), m.group("org")
    predicate = predicate_for_role(role)
    org = org.split(";")[0].strip()
    if predicate == "interest_in" or len(org) < 2:
        return None
    return predicate, org


def money(value) -> str:
    """£ amount from a number or a numeric string; anything else as given."""
    try:
        x = float(str(value).replace(",", "").replace("£", ""))
    except ValueError:
        return str(value)
    return f"£{x:,.0f}" if x == int(x) else f"£{x:,.2f}"


def _company_number(reg: str) -> str:
    reg = reg.strip().upper().replace(" ", "")
    return reg.zfill(8) if reg.isdigit() else reg


class Parliament:
    name = "parliament"
    schemes = ("parl-member", "parl-party", "parl-text")
    licence = LICENCE

    def __init__(self, http: Http):
        self.http = http
        self.warnings: list[str] = []

    # ---- search ------------------------------------------------------
    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        if type == "org":
            return []  # parties and organisations are reached through members
        data = self.http.get_json(f"{MEMBERS}/Members/Search", params={"Name": name, "take": 20})
        refs = []
        for item in data.get("items", []):
            v = item.get("value", {})
            hm = v.get("latestHouseMembership") or {}
            house = HOUSES.get(hm.get("house"), "")
            party = (v.get("latestParty") or {}).get("name", "")
            start = (hm.get("membershipStartDate") or "")[:4]
            end = (hm.get("membershipEndDate") or "")[:4]
            when = f"{start}–{end}" if end else (f"since {start}" if start else "")
            where = hm.get("membershipFrom") or ""
            desc = ", ".join(x for x in (f"{house} member" if house else "", party, where, when) if x)
            refs.append(Ref("parl-member", str(v["id"]), v.get("nameDisplayAs", str(v["id"])),
                            "person", desc))
        return rank_candidates(refs, type, hint)

    # ---- links -------------------------------------------------------
    def links(self, ref: Ref) -> list[FoundClaim]:
        self.warnings = []
        if ref.scheme != "parl-member":
            return []
        try:
            member = self.http.get_json(f"{MEMBERS}/Members/{ref.value}").get("value", {})
        except NotFound:
            self.warnings.append(f"member {ref.value} not found")
            return []
        me = Ref("parl-member", ref.value, member.get("nameDisplayAs", ref.label), "person")
        url = f"{SITE}/{ref.value}/registeredinterests"
        out: list[FoundClaim] = []

        party = member.get("latestParty") or {}
        if party.get("id") and party.get("name"):
            out.append(self._claim(me, "party_member_of", Ref("parl-party", str(party["id"]), party["name"], "org"),
                                   f"party/{ref.value}/{party['id']}", f"{SITE}/{ref.value}/career",
                                   "high"))
        out += self._commons(me, url)
        house = (member.get("latestHouseMembership") or {}).get("house")
        if house == 2:
            out += self._lords(me, url)
        return out

    def _claim(self, subject, predicate, obj, record_id, url, confidence="high",
               start=None, end=None, quote=None, extra=None) -> FoundClaim:
        return FoundClaim(subject=subject, predicate=predicate, object=obj, source=self.name,
                          record_id=record_id, licence=LICENCE, url=url, confidence=confidence,
                          start=start, end=end, quote=quote, extra=extra or {})

    def _text_ref(self, me: Ref, name: str, type: str) -> Ref:
        return Ref("parl-text", f"{me.value}/{norm(name) or name.lower()}", name.strip(), type,
                   f"named in the register of {me.label}")

    def _commons(self, me: Ref, url: str) -> list[FoundClaim]:
        items: list[dict] = []
        skip = 0
        for _ in range(MAX_PAGES):
            data = self.http.get_json(f"{INTERESTS}/Interests",
                                      params={"MemberId": me.value, "Take": 100, "Skip": skip})
            batch = data.get("items", []) or []
            items += batch
            skip += len(batch)
            if not batch or skip >= data.get("totalResults", 0):
                break
        out = []
        for it in items:
            if it.get("parentInterestId"):
                continue  # ad hoc payments under an employment already listed
            f = {x["name"]: x.get("value") for x in it.get("fields", [])}
            if SKIP_FIELDS & set(f):
                continue
            cat = (it.get("category") or {}).get("name", "")
            rid = f"commons/{it['id']}"
            start = f.get("StartDate") or f.get("ReceivedDate") or f.get("AcceptedDate") or f.get("RegistrableDate") or f.get("AroseOn")
            end = f.get("EndDate") or f.get("ReceivedEndDate")
            summary = it.get("summary")
            extra = {"category": cat}

            if f.get("PayerName"):
                payer = self._text_ref(me, f["PayerName"], "person" if f.get("PayerIsPrivateIndividual") else "org")
                pred = "director_of" if f.get("IsPaidAsDirectorOfPayer") else "paid_by"
                out.append(self._claim(me, pred, payer, rid, url, "high", start, end, summary, extra))
            elif f.get("DonorName") or f.get("DonorCompanyName"):
                out.append(self._donor_claim(me, f, cat, rid, url, start, end, summary, extra))
            elif f.get("OrganisationName"):
                org = self._text_ref(me, f["OrganisationName"], "org")
                quote = "; ".join(x for x in (summary, f.get("ShareholdingThreshold")) if x)
                out.append(self._claim(me, "shareholder_of", org, rid, url, "high", start, end, quote, extra))
            elif isinstance(f.get("Donors"), list):
                for n, d in enumerate(f["Donors"]):
                    if isinstance(d, dict):
                        out.append(self._donor_claim(me, d, cat, f"{rid}/{n}", url, start, end, summary, extra))
        return out

    def _donor_claim(self, me, f, cat, rid, url, start, end, summary, extra) -> FoundClaim:
        status = (f.get("DonorStatus") or "").lower()
        ident, ident_src = f.get("DonorCompanyIdentifier"), f.get("DonorCompanyIdentifierSource") or ""
        name = f.get("DonorCompanyName") or f.get("DonorName") or f.get("Name") or "unnamed donor"
        if ident and "companies house" in ident_src.lower():
            donor = Ref("ch-company", _company_number(str(ident)), name, "org")
        else:
            donor = self._text_ref(me, name, "person" if status == "individual" else "org")
        lowered = cat.lower()
        if "donation" in lowered:
            pred = "donated_to"
        elif "visit" in lowered:
            pred = "funded_visit_of"
        elif "gift" in lowered:
            pred = "gave_gift_to"
        else:
            pred = "registered_interest_with"
        quote = summary
        if f.get("Value") is not None:
            quote = f"{summary} ({money(f['Value'])})" if summary else money(f["Value"])
        return self._claim(donor, pred, me, rid, url, "high", start, end, quote, extra)

    def _lords(self, me: Ref, url: str) -> list[FoundClaim]:
        data = self.http.get_json(f"{MEMBERS}/LordsInterests/Register", params={"searchTerm": me.label})
        out = []
        found = False
        for item in data.get("items", []):
            v = item.get("value", {})
            if str((v.get("member") or {}).get("id")) != me.value:
                continue  # matched by name; keep only this member's own entry
            found = True
            for cat in v.get("interestCategories", []):
                for interest in self._flatten(cat.get("interests", [])):
                    if interest.get("deletedWhen"):
                        continue
                    text = interest.get("interest") or ""
                    parsed = parse_lords_interest(text, cat.get("name", ""))
                    if not parsed:
                        continue
                    pred, org = parsed
                    out.append(self._claim(
                        me, pred, self._text_ref(me, org, "org"), f"lords/{interest['id']}", url,
                        "low", (interest.get("createdWhen") or "")[:10] or None, None, text,
                        {"category": cat.get("name", ""), "parsed": True},
                    ))
        if not found:
            self.warnings.append(f"no Lords register entry found for member {me.value}")
        return out

    # ---- organisations named in the registers -------------------------
    def mentions(self, names: list[str]) -> tuple[dict[str, list[FoundClaim]], list[str]]:
        """Register entries that name each organisation, from the latest Commons register
        (one zip download) and a Lords register search per name. Returns claims per name and
        warnings. Matching is on the name, so each organisation's matches need a person to
        confirm they mean it."""
        warnings: list[str] = []
        out: dict[str, list[FoundClaim]] = {n: [] for n in names}
        keys = {n: norm(n) for n in names if norm(n)}

        # Commons: which interests name which organisation, then the member's claims for them.
        wanted: dict[str, dict[str, set[str]]] = {}  # member id -> interest id -> names
        for row in self._commons_rows(warnings):
            values = [row.get(c) for c in COMMONS_NAME_COLUMNS] + \
                     [v for k, v in row.items() if k.startswith("Donors_Name_")]
            for n, key in keys.items():
                if any(v and name_matches(key, norm(v)) for v in values):
                    iid = row.get("Parent Interest ID") or row["ID"]
                    wanted.setdefault(row["MNIS ID"], {}).setdefault(str(iid), set()).add(n)
        for mid, interests in wanted.items():
            try:
                claims = self.links(Ref("parl-member", str(mid), "", "person"))
            except SourceError as e:
                warnings.append(f"member {mid}: {e}")
                continue
            for c in claims:
                iid = c.record_id.split("/")[1] if c.record_id.startswith("commons/") else None
                for n in interests.get(iid, ()):
                    other = c.object if c.subject.value == str(mid) else c.subject
                    if other.scheme == "ch-company" or name_matches(keys[n], norm(other.label)):
                        out[n].append(c)

        # Lords: the register search matches loosely, so keep entries with the name itself.
        for n, key in keys.items():
            for page in range(1, 6):
                try:
                    data = self.http.get_json(f"{MEMBERS}/LordsInterests/Register",
                                              params={"searchTerm": n, "page": page})
                except SourceError as e:
                    warnings.append(f"Lords search for {n}: {e}")
                    break
                items = data.get("items", []) or []
                for item in items:
                    v = item.get("value", {})
                    m = v.get("member") or {}
                    me = Ref("parl-member", str(m.get("id")), m.get("nameDisplayAs", ""), "person")
                    for cat in v.get("interestCategories", []):
                        for interest in self._flatten(cat.get("interests", [])):
                            text = interest.get("interest") or ""
                            if interest.get("deletedWhen") or not name_matches(key, norm(text), free_text=True):
                                continue
                            if len(key.split()) < 2 and not re.search(rf"(?<!\w){re.escape(n.strip())}(?!\w)", text):
                                continue  # one-word names: as written, capitals included ("SustainAbility")
                            out[n].append(self._claim(
                                me, predicate_for_role(text), self._text_ref(me, n, "org"),
                                f"lords/{interest['id']}", f"{SITE}/{me.value}/registeredinterests", "low",
                                (interest.get("createdWhen") or "")[:10] or None, None, text,
                                {"category": cat.get("name", ""), "matched_name": n}))
                if len(items) < 20 or page * 20 >= data.get("totalResults", 0):
                    break
        return out, warnings

    def _commons_rows(self, warnings: list[str]) -> list[dict]:
        """Every entry in the latest published Commons register, from its CSV export."""
        import csv
        import io
        import zipfile
        try:
            reg = self.http.get_json(f"{INTERESTS}/Registers", params={"Take": 1})
            rid = reg["items"][0]["id"]
            blob = self.http.get_bytes(f"{INTERESTS}/Interests/csv", params={"RegisterId": rid})
        except (SourceError, KeyError, IndexError) as e:
            warnings.append(f"Commons register download failed: {e}")
            return []
        rows = []
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for info in z.infolist():
                with z.open(info) as f:
                    rows += list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))
        return rows

    def _flatten(self, interests: list) -> list[dict]:
        out = []
        for i in interests or []:
            out.append(i)
            out += self._flatten(i.get("childInterests") or [])
        return out
