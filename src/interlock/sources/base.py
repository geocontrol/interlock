"""What every source adapter looks like, and a polite cached HTTP client."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Protocol

import httpx

from .. import USER_AGENT
from ..model import Candidate, FoundClaim, Ref
from ..store import Store


class Source(Protocol):
    name: str  # e.g. "wikidata", "companies-house"
    schemes: tuple[str, ...]  # identifier schemes this source issues and can expand
    licence: str

    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        """Possible matches for a name. A person confirms; nothing is merged here."""

    def links(self, ref: Ref) -> list[FoundClaim]:
        """Known links for an entity this source has an ID for."""


class SourceError(RuntimeError):
    pass


class NotFound(SourceError):
    pass


def rank_candidates(refs: list[Ref], type: str = "unknown", hint: str | None = None) -> list[Candidate]:
    """Turn a source's own ordering into scores, then adjust for type and hint.

    Scores are relative within one search (best = 1.0). They help a person choose;
    they never cause a merge on their own.
    """
    if not refs:
        return []
    hint_words = {w for w in (hint or "").lower().split() if len(w) > 2}
    scored = []
    for rank, ref in enumerate(refs):
        score = 1.0 - rank / (len(refs) + 1)
        if type != "unknown" and ref.type != type:
            score *= 0.3  # keep it visible, but lower
        if hint_words and hint_words & set(ref.description.lower().replace(",", " ").split()):
            score += 0.3  # the description shares words with the user's hint
        scored.append((ref, score))
    top = max(s for _, s in scored)
    return sorted((Candidate(r, round(s / top, 3)) for r, s in scored), key=lambda c: -c.score)


class Http:
    """GET JSON with caching (30 days, in the project's store), 429 back-off and an
    optional minimum gap between requests to stay under a source's rate limit.

    Headers (including any API key) are never part of the cache key or the cache.
    """

    def __init__(self, store: Store | None, client: httpx.Client | None = None,
                 max_retries: int = 3, sleep=time.sleep, min_interval: float = 0.0,
                 auth: tuple[str, str] | None = None, headers: dict | None = None,
                 clock=time.monotonic):
        self.store = store
        self.client = client or httpx.Client(timeout=60)
        self.client.headers["User-Agent"] = USER_AGENT
        if auth:
            self.client.auth = httpx.BasicAuth(*auth)
        if headers:
            self.client.headers.update(headers)
        self.max_retries = max_retries
        self.sleep = sleep
        self.min_interval = min_interval
        self.clock = clock
        self._last = None
        self.requests = 0  # network requests made (cache hits not counted)

    def _throttle(self) -> None:
        if self.min_interval and self._last is not None:
            gap = self.clock() - self._last
            if gap < self.min_interval:
                self.sleep(self.min_interval - gap)
        self._last = self.clock()

    def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        """A binary download (e.g. a register's zip), cached like JSON answers."""
        import base64
        key = "bytes:" + hashlib.sha256(json.dumps([url, sorted((params or {}).items())]).encode()).hexdigest()
        if self.store is not None:
            hit = self.store.cache_get(key)
            if hit is not None:
                return base64.b64decode(hit)
        host = httpx.URL(url).host
        self._throttle()
        self.requests += 1
        try:
            resp = self.client.get(url, params=params)
        except httpx.HTTPError as e:
            raise SourceError(f"Could not reach {host}: {type(e).__name__}") from e
        if resp.status_code >= 400:
            raise SourceError(f"{host} returned {resp.status_code}")
        if self.store is not None:
            self.store.cache_put(key, base64.b64encode(resp.content).decode())
        return resp.content

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None) -> dict:
        key = hashlib.sha256(
            json.dumps([url, sorted((params or {}).items())]).encode()
        ).hexdigest()
        if self.store is not None:
            hit = self.store.cache_get(key)
            if hit is not None:
                return json.loads(hit)
        host = httpx.URL(url).host
        for attempt in range(self.max_retries + 1):
            self._throttle()
            self.requests += 1
            try:
                resp = self.client.get(url, params=params, headers=headers)
            except httpx.HTTPError as e:
                raise SourceError(f"Could not reach {host}: {type(e).__name__}") from e
            if resp.status_code == 429 and attempt < self.max_retries:
                wait = resp.headers.get("Retry-After", "")
                self.sleep(min(float(wait) if wait.isdigit() else 2 ** attempt * 5, 120))
                continue
            if resp.status_code == 404:
                raise NotFound(f"{host} has no record at {httpx.URL(url).path}")
            if resp.status_code in (401, 403):
                raise SourceError(f"{host} refused the request ({resp.status_code}): check the API key")
            if resp.status_code >= 400:
                raise SourceError(f"{host} returned {resp.status_code}")
            data = resp.json()
            if self.store is not None:
                self.store.cache_put(key, resp.text)
            return data
        raise SourceError(f"{host} kept asking us to slow down (429)")
