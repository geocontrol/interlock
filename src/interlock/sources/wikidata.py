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

from ..model import Candidate, FoundClaim, Ref
from .base import Http, SourceError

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


class Wikidata:
    scheme = "wikidata"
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

    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        data = self.http.get_json(API, params={
            "action": "wbsearchentities", "search": name, "language": "en",
            "uselang": "en", "type": "item", "limit": 10, "format": "json",
        })
        hits = data.get("search", [])
        if not hits:
            return []
        ents = self._entities([h["id"] for h in hits], props="claims")
        hint_words = {w for w in (hint or "").lower().split() if len(w) > 2}
        out = []
        for rank, h in enumerate(hits):
            qid = h["id"]
            ref_type = "person" if _is_human(ents.get(qid, {})) else "org"
            desc = h.get("description", "")
            score = 1.0 - rank / (len(hits) + 1)
            if type != "unknown" and ref_type != type:
                score *= 0.3  # keep it visible, but lower
            if hint_words and hint_words & set(desc.lower().split()):
                score += 0.3  # the description shares words with the user's hint
            out.append(Candidate(Ref(self.scheme, qid, h.get("label", qid), ref_type, desc), score))
        top = max(c.score for c in out)
        out = [Candidate(c.ref, round(c.score / top, 3)) for c in out]
        return sorted(out, key=lambda c: -c.score)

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
