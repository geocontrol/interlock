"""A synthetic network. Every person and organisation here is made up.

    Person A --board_member_of--> Example Gallery Trust
    Person A --director_of------> Example Holdings Ltd
    Person B --board_member_of--> Example Holdings Ltd
    Person B --chair_of---------> Sample Arts Foundation
    Example Holdings Ltd --owns--> Example Media Group
"""

from __future__ import annotations

from interlock.model import Candidate, FoundClaim, Ref

W = "wikidata"
PERSON_A = Ref(W, "Q9000001", "Person A", "person", "synthetic trustee")
PERSON_A2 = Ref(W, "Q9000009", "Person A", "person", "synthetic footballer")
PERSON_B = Ref(W, "Q9000002", "Person B", "person", "synthetic businessperson")
GALLERY = Ref(W, "Q9000101", "Example Gallery Trust", "org", "synthetic gallery")
HOLDINGS = Ref(W, "Q9000102", "Example Holdings Ltd", "org", "synthetic company")
FOUNDATION = Ref(W, "Q9000103", "Sample Arts Foundation", "org", "synthetic foundation")
MEDIA = Ref(W, "Q9000104", "Example Media Group", "org", "synthetic publisher")

EDGES = [
    (PERSON_A, "board_member_of", GALLERY, "high"),
    (PERSON_A, "director_of", HOLDINGS, "medium"),
    (PERSON_B, "board_member_of", HOLDINGS, "high"),
    (PERSON_B, "chair_of", FOUNDATION, "medium"),
    (HOLDINGS, "owns", MEDIA, "low"),
]


def claim(s, p, o, conf, n):
    return FoundClaim(subject=s, predicate=p, object=o, source=W, record_id=f"stmt-{n}",
                      licence="CC0-1.0", url=f"https://example.org/{n}", confidence=conf)


class FakeSource:
    name = W
    scheme = W
    schemes = (W,)
    licence = "CC0-1.0"

    def __init__(self):
        self.lookups: list[str] = []

    def search(self, name, type="unknown", hint=None):
        refs = [PERSON_A, PERSON_A2, PERSON_B, GALLERY, HOLDINGS, FOUNDATION, MEDIA]
        return [Candidate(r, 0.9 - i * 0.1) for i, r in enumerate(x for x in refs if x.label == name)]

    def links(self, ref):
        self.lookups.append(ref.value)
        return [claim(s, p, o, c, n) for n, (s, p, o, c) in enumerate(EDGES)
                if ref.value in (s.value, o.value)]
