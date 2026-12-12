"""What an organisation says it does, and how others describe its politics, from sources.

Interlock doesn't decide anyone's political leaning. It shows what each source says, with
the quote and the licence:
  - Charity Commission: the charity's own account of its activities, and its legal objects.
  - Wikidata: a short description, and "political alignment" (P1387) and "political
    ideology" (P1142) where editors have recorded them.
  - Wikipedia: the article's opening paragraph, and any political terms it uses
    ("described_as"), each with the sentence it came from.

Charities must not be party-political, whatever their reputation; the app says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Fact:
    kind: str
    value: str
    record_id: str
    licence: str
    url: str | None = None
    quote: str | None = None


# Political terms looked for in Wikipedia's opening paragraph. Longest first, so
# "classical liberal" wins over "liberal".
TERMS = [
    "far-right", "far-left", "centre-right", "center-right", "centre-left", "center-left", "right-wing",
    "left-wing", "right-leaning", "left-leaning", "classical liberal", "social democratic", "free-market",
    "free market", "neoliberal", "neoconservative", "libertarian", "conservative", "progressive", "socialist",
    "eurosceptic", "pro-european", "pro-brexit", "centrist", "non-partisan", "nonpartisan", "cross-party",
    "politically independent", "liberal", "green",
]
_TERM_RE = re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in TERMS) + r")(?![\w-])", re.I)
CANON = {"center-right": "centre-right", "center-left": "centre-left", "free market": "free-market",
         "nonpartisan": "non-partisan"}


def described_as(text: str) -> list[tuple[str, str]]:
    """(term, sentence) for each political term in the text, first sentence per term."""
    out: dict[str, str] = {}
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        taken: list[tuple[int, int]] = []
        for m in _TERM_RE.finditer(sentence):
            term = CANON.get(m.group(1).lower(), m.group(1).lower())
            if term == "green" and not re.search(r"\bgreen (politics|economy|growth|party|movement)", sentence, re.I):
                continue  # "green" is too common to count on its own
            if term == "conservative" and m.group(1)[0] == "C" and m.start() > 0:
                # Capitalised mid-sentence it names the party, often a person's ("Kenneth X (Conservative)").
                if not sentence[m.start():].startswith("Conservative Party"):
                    continue
                term = "mentions the Conservative Party"
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            out.setdefault(term, sentence.strip())
    return list(out.items())


def fetch_profiles(store, sources: dict, entities: list, progress=None) -> tuple[int, int, list[str]]:
    """Fetch facts for each entity from every source that has something to say.
    Returns (entities with facts, facts stored, warnings)."""
    from .sources.base import SourceError
    wd, cc, wp = sources.get("wikidata"), sources.get("charity-commission"), sources.get("wikipedia")
    warnings: list[str] = []
    done = stored = 0
    qids = {e["id"]: v for e in entities for s, v in store.identifiers(e["id"]) if s == "wikidata"}
    wd_facts, titles = ({}, {})
    if wd and qids:
        try:
            wd_facts, titles = wd.profiles(list(set(qids.values())))
        except SourceError as err:
            warnings.append(f"wikidata: {err}")
    for n, e in enumerate(entities, 1):
        got = 0
        q = qids.get(e["id"])
        if q and q in wd_facts:
            got += store.set_facts(e["id"], "wikidata", wd_facts[q])
        if wp and q and titles.get(q):
            try:
                got += store.set_facts(e["id"], "wikipedia", wp.profile(titles[q]))
            except SourceError as err:
                warnings.append(f"wikipedia, {e['name']}: {err}")
        if cc:
            for s, v in store.identifiers(e["id"]):
                if s == "cc-charity":
                    try:
                        got += store.set_facts(e["id"], "charity-commission", cc.profile(v))
                    except SourceError as err:
                        warnings.append(f"charity-commission, {e['name']}: {err}")
                    break
        done += bool(got)
        stored += got
        if progress:
            progress(n, len(entities))
    return done, stored, warnings
