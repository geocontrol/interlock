"""English Wikipedia: an article's opening paragraph, for an organisation's profile.

Access: the REST API page summary (en.wikipedia.org/api/rest_v1/page/summary/{title}),
with Interlock's User-Agent. Titles come from Wikidata's sitelinks, never from a name search.
Licence: CC BY-SA 4.0 (the site's API rightsinfo, checked 12 December 2026). Each fact links
to its article; anything built from the text is share-alike.
Used for organisations only. No people's pages are fetched.
"""

from __future__ import annotations

from urllib.parse import quote

from ..profile import Fact, described_as
from .base import Http, NotFound

API = "https://en.wikipedia.org/api/rest_v1/page/summary/"
LICENCE = "CC-BY-SA-4.0 (English Wikipedia)"


class Wikipedia:
    name = "wikipedia"
    schemes = ()
    licence = LICENCE

    def __init__(self, http: Http):
        self.http = http

    def profile(self, title: str) -> list[Fact]:
        try:
            d = self.http.get_json(API + quote(title.replace(" ", "_"), safe=""))
        except NotFound:
            return []
        text = (d.get("extract") or "").strip()
        if not text or d.get("type") == "disambiguation":
            return []
        url = d.get("content_urls", {}).get("desktop", {}).get("page") or f"https://en.wikipedia.org/wiki/{quote(title)}"
        rid = f"enwiki:{title}@{d.get('revision', '')}"
        facts = [Fact("summary", text, rid, LICENCE, url)]
        facts += [Fact("described_as", term, rid, LICENCE, url, sentence) for term, sentence in described_as(text)]
        return facts
