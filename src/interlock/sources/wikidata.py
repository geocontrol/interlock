"""Wikidata: names to Q-numbers, and Q-numbers to board seats, ownership and memberships.

Licence: structured data is CC0 1.0 (https://www.wikidata.org/wiki/Wikidata:Licensing,
checked 11 December 2026). Query service limits: 60 s per query, 5 parallel per IP,
429 with Retry-After when over (we back off; see base.Http).

Most work goes through the Action API (`wbgetentities`), which is fast and returns
statements with their dates, references and rank. The SPARQL query service is used only
for one small question: which statements point *at* an entity (e.g. "who has this
organisation as a board seat"), because the Action API can't answer that.
"""

from __future__ import annotations

import re

from ..model import Candidate, FoundClaim, Ref
from .base import Http, SourceError, rank_candidates

API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
LICENCE = "CC0-1.0"
HUMAN = "Q5"
BATCH = 50  # wbgetentities limit

# Wikidata property -> (our predicate, which side is the person/org doing it).
#   "value": statement `X Pnn V` means  V <predicate> X   (e.g. org P3320 person)
#   "item":  statement `X Pnn V` means  X <predicate> V   (e.g. person P108 org)
PROPERTIES: dict[str, tuple[str, str]] = {
    "P3320": ("board_member_of", "value"),
    "P488": ("chair_of", "value"),
    "P169": ("chief_executive_of", "value"),
    "P1037": ("director_of", "value"),
    "P108": ("employed_by", "item"),
    "P463": ("member_of", "item"),
    "P102": ("party_member_of", "item"),
    "P127": ("owns", "value"),  # X owned by V  -> V owns X
    "P1830": ("owns", "item"),  # X owner of V  -> X owns V
    "P749": ("parent_of", "value"),  # X parent org V -> V parent_of X
    "P355": ("parent_of", "item"),  # X subsidiary V -> X parent_of V
    "P112": ("founded", "value"),  # X founded by V -> V founded X
}

# Incoming links are fetched only for these: for the rest (employer, member of,
# party) an organisation can have thousands of incoming statements.
INCOMING = ["P3320", "P488", "P169", "P1037", "P127", "P1830", "P749", "P355", "P112"]

INCOMING_QUERY = "SELECT ?other ?stmt WHERE {{ ?stmt ps:{pid} wd:{qid} . ?other p:{pid} ?stmt . }} LIMIT {limit}"


def _date(snaks: list | None) -> str | None:
    """First time qualifier as YYYY-MM-DD (or shorter, by precision)."""
    for snak in snaks or []:
        dv = snak.get("datavalue")
        if not dv:
            continue
        t = dv["value"]["time"].lstrip("+")
        precision = dv["value"].get("precision", 11)
        if precision >= 11:
            return t[:10]
        if precision == 10:
            return t[:7]
        return t[:4]
    return None


def _target(statement: dict) -> str | None:
    dv = statement.get("mainsnak", {}).get("datavalue")
    if not dv or dv.get("type") != "wikibase-entityid":
        return None
    return dv["value"].get("id")


def _label(entity: dict) -> str:
    labels = entity.get("labels", {})
    for lang in ("en", "mul"):
        if lang in labels:
            return labels[lang]["value"]
    return entity.get("id", "")


# Artworks and other objects show up as "owned by" a museum. They aren't people or
# organisations, so links to anything with these properties are skipped:
# creator, inventory number, collection, material used.
OBJECT_PROPS = ("P170", "P217", "P195", "P186")


def _is_object(entity: dict) -> bool:
    claims = entity.get("claims", {})
    return any(p in claims for p in OBJECT_PROPS)


def _is_human(entity: dict) -> bool:
    return any(_target(s) == HUMAN for s in entity.get("claims", {}).get("P31", []))


# Wikidata properties holding other sources' IDs for the same entity.
SAME_AS = {
    "P2622": "ch-company",  # Companies House company ID
    "P5297": "ch-officer",  # Companies House officer ID
    "P3057": "cc-charity",  # Charity Commission (England and Wales) number
}


def _string_values(statements: list) -> list[str]:
    out = []
    for st in statements:
        if st.get("rank") == "deprecated":
            continue
        dv = st.get("mainsnak", {}).get("datavalue")
        if dv and dv.get("type") == "string":
            out.append(dv["value"])
    return out


class Wikidata:
    name = "wikidata"
    scheme = "wikidata"
    schemes = ("wikidata",)
    licence = LICENCE

    def __init__(self, http: Http, limit: int = 500):
        self.http = http
        self.limit = limit
        self.warnings: list[str] = []

    def _entities(self, ids: list[str], props: str = "labels|descriptions|claims") -> dict[str, dict]:
        out: dict[str, dict] = {}
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), BATCH):
            data = self.http.get_json(API, params={
                "action": "wbgetentities", "ids": "|".join(ids[i:i + BATCH]),
                "props": props, "languages": "en|mul", "format": "json",
            })
            for qid, ent in data.get("entities", {}).items():
                if "missing" not in ent:
                    out[qid] = ent
        return out

    def profiles(self, qids: list[str]) -> tuple[dict[str, list], dict[str, str]]:
        """Description, political alignment (P1387), political ideology (P1142) and website
        (P856) for each item, plus its English Wikipedia title."""
        from ..profile import Fact
        ents = self._entities(qids, props="descriptions|claims|sitelinks")
        targets = {t for e in ents.values() for p in ("P1387", "P1142")
                   for st in e.get("claims", {}).get(p, []) if (t := _target(st))}
        names = {q: _label(e) for q, e in self._entities(list(targets), props="labels").items()} if targets else {}
        facts: dict[str, list] = {}
        titles: dict[str, str] = {}
        for q, e in ents.items():
            url = f"https://www.wikidata.org/wiki/{q}"
            out = []
            desc = (e.get("descriptions", {}).get("en") or {}).get("value")
            if desc:
                out.append(Fact("description", desc, q, LICENCE, url))
            for p, kind in (("P1387", "alignment"), ("P1142", "ideology")):
                for st in e.get("claims", {}).get(p, []):
                    if st.get("rank") == "deprecated":
                        continue
                    t = _target(st)
                    if t and names.get(t):
                        out.append(Fact(kind, names[t], f"{q}/{p}/{t}", LICENCE, url))
            for v in _string_values(e.get("claims", {}).get("P856", []))[:1]:
                out.append(Fact("website", v, f"{q}/P856", LICENCE, url))
            facts[q] = out
            title = (e.get("sitelinks", {}).get("enwiki") or {}).get("title")
            if title:
                titles[q] = title
        return facts, titles

    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        data = self.http.get_json(API, params={
            "action": "wbsearchentities", "search": name, "language": "en",
            "uselang": "en", "type": "item", "limit": 10, "format": "json",
        })
        hits = data.get("search", [])
        if not hits:
            return []
        ents = self._entities([h["id"] for h in hits], props="claims")
        refs = [Ref(self.scheme, h["id"], h.get("label", h["id"]),
                    "person" if _is_human(ents.get(h["id"], {})) else "org",
                    h.get("description", "")) for h in hits]
        return rank_candidates(refs, type, hint)

    def same_as(self, ref: Ref) -> list[Ref]:
        """Other sources' IDs that Wikidata records for this entity (e.g. company number)."""
        ent = self._entities([ref.value], props="claims").get(ref.value, {})
        out = []
        for pid, scheme in SAME_AS.items():
            for value in _string_values(ent.get("claims", {}).get(pid, [])):
                out.append(Ref(scheme, value, ref.label, ref.type, f"from Wikidata {pid}"))
        return out

    def members_of_class(self, cls: str | None, country: str | None = None,
                         include_dissolved: bool = False,
                         items: list[str] | None = None) -> list[tuple[Ref, list[Ref]]]:
        """Items that are an instance of `cls` or a subclass of it (e.g. Q155271, think
        tank), optionally in `country` (e.g. Q145, United Kingdom) directly or through
        their headquarters; or the given `items`. Each comes with the Companies House and
        charity numbers Wikidata records for it."""
        for q in [cls, country, *(items or [])]:
            if q is not None and not re.fullmatch(r"Q[1-9][0-9]*", q):
                raise SourceError(f"{q!r} isn't a Wikidata item ID like Q155271")
        if items:
            where = ["VALUES ?item { " + " ".join(f"wd:{q}" for q in items) + " }"]
        else:
            where = [f"?item wdt:P31/wdt:P279* wd:{cls} ."]
            if country:
                where.append(f"{{ ?item wdt:P17 wd:{country} }} UNION {{ ?item wdt:P159/wdt:P17 wd:{country} }}")
            if not include_dissolved:
                where.append("FILTER NOT EXISTS { ?item wdt:P576 ?ended }")
        query = ("SELECT DISTINCT ?item ?itemLabel ?itemDescription ?ch ?cc WHERE { " + " ".join(where) +
                 " OPTIONAL { ?item wdt:P2622 ?ch } OPTIONAL { ?item wdt:P3057 ?cc }"
                 ' SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
        data = self.http.get_json(SPARQL, params={"query": query, "format": "json"},
                                  headers={"Accept": "application/sparql-results+json"})
        items: dict[str, tuple[Ref, list[Ref]]] = {}
        for b in data.get("results", {}).get("bindings", []):
            qid = b["item"]["value"].rsplit("/", 1)[-1]
            label = b.get("itemLabel", {}).get("value", qid)
            if qid not in items:
                items[qid] = (Ref("wikidata", qid, label, "org", b.get("itemDescription", {}).get("value", "")), [])
            others = items[qid][1]
            if "ch" in b:
                ref = Ref("ch-company", b["ch"]["value"].strip(), label, "org",
                          "company number from Wikidata (P2622)")
                if ref not in others:
                    others.append(ref)
            if "cc" in b:
                ref = Ref("cc-charity", b["cc"]["value"].strip(), label, "org",
                          "charity number from Wikidata (P3057)")
                if ref not in others:
                    others.append(ref)
        return sorted(items.values(), key=lambda x: x[0].label.lower())

    def _incoming(self, qid: str) -> list[tuple[str, str, str]]:
        """(property, other entity, statement id) for statements pointing at qid.

        One small query per property: the query service handles these quickly, where a
        single UNION of them all can time out. A failure for one property is reported
        as a warning and the rest still run.
        """
        out = []
        for pid in INCOMING:
            try:
                data = self.http.get_json(
                    SPARQL,
                    params={"query": INCOMING_QUERY.format(pid=pid, qid=qid, limit=self.limit),
                            "format": "json"},
                    headers={"Accept": "application/sparql-results+json"},
                )
            except SourceError as e:
                self.warnings.append(f"incoming {pid} for {qid}: {e}")
                continue
            for b in data.get("results", {}).get("bindings", []):
                other = b["other"]["value"].rsplit("/", 1)[-1]
                # statement URI .../statement/Q123-GUID  ->  statement id Q123$GUID
                stmt = b["stmt"]["value"].rsplit("/", 1)[-1].replace("-", "$", 1)
                out.append((pid, other, stmt))
        return out

    def links(self, ref: Ref) -> list[FoundClaim]:
        qid = ref.value
        self.warnings = []
        # (item entity, property, statement) for every statement we'll turn into a claim
        found: list[tuple[str, str, dict]] = []

        me = self._entities([qid], props="claims").get(qid, {})
        for pid in PROPERTIES:
            for st in me.get("claims", {}).get(pid, []):
                found.append((qid, pid, st))

        incoming = self._incoming(qid)
        if incoming:
            others = self._entities([o for _, o, _ in incoming], props="claims")
            for pid, other, stmt_id in incoming:
                for st in others.get(other, {}).get("claims", {}).get(pid, []):
                    if st.get("id", "").lower() == stmt_id.lower():
                        found.append((other, pid, st))

        found = [(i, p, s) for i, p, s in found
                 if s.get("rank") != "deprecated" and _target(s)]
        involved = {qid} | {i for i, _, _ in found} | {_target(s) for _, _, s in found}
        info = self._entities(sorted(involved), props="labels|claims")

        before = len(found)
        found = [(i, p, s) for i, p, s in found
                 if not _is_object(info.get(i, {})) and not _is_object(info.get(_target(s), {}))]
        if len(found) < before:
            self.warnings.append(f"skipped {before - len(found)} links to artworks or objects")

        def to_ref(q: str) -> Ref:
            if q == qid:
                return ref
            e = info.get(q, {})
            return Ref(self.scheme, q, _label(e) or q, "person" if _is_human(e) else "org")

        out = []
        for item_q, pid, st in found:
            predicate, actor_side = PROPERTIES[pid]
            item, value = to_ref(item_q), to_ref(_target(st))
            subject, obj = (value, item) if actor_side == "value" else (item, value)
            quals = st.get("qualifiers", {})
            out.append(FoundClaim(
                subject=subject, predicate=predicate, object=obj,
                source=self.scheme, record_id=st["id"], licence=LICENCE,
                url=f"https://www.wikidata.org/wiki/{item_q}#{st['id']}",
                confidence="high" if st.get("references") else "medium",
                start=_date(quals.get("P580")), end=_date(quals.get("P582")),
                extra={"property": pid},
            ))
        return out
