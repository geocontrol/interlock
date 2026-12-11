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
    scheme: str  # identifier scheme this source issues, e.g. "wikidata"
    licence: str

    def search(self, name: str, type: str = "unknown", hint: str | None = None) -> list[Candidate]:
        """Possible matches for a name. A person confirms; nothing is merged here."""

    def links(self, ref: Ref) -> list[FoundClaim]:
        """Known links for an entity this source has an ID for."""


class SourceError(RuntimeError):
    pass


class Http:
    """GET JSON with caching (30 days, in the project's store) and 429 back-off."""

    def __init__(self, store: Store | None, client: httpx.Client | None = None,
                 max_retries: int = 3, sleep=time.sleep):
        self.store = store
        self.client = client or httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT})
        self.client.headers["User-Agent"] = USER_AGENT
        self.max_retries = max_retries
        self.sleep = sleep

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None) -> dict:
        key = hashlib.sha256(
            json.dumps([url, sorted((params or {}).items())]).encode()
        ).hexdigest()
        if self.store is not None:
            hit = self.store.cache_get(key)
            if hit is not None:
                return json.loads(hit)
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.get(url, params=params, headers=headers)
            except httpx.HTTPError as e:
                raise SourceError(f"Could not reach {httpx.URL(url).host}: {e}") from e
            if resp.status_code == 429 and attempt < self.max_retries:
                wait = resp.headers.get("Retry-After", "")
                self.sleep(min(float(wait) if wait.isdigit() else 2 ** attempt * 5, 120))
                continue
            if resp.status_code >= 400:
                raise SourceError(f"{httpx.URL(url).host} returned {resp.status_code}")
            data = resp.json()
            if self.store is not None:
                self.store.cache_put(key, resp.text)
            return data
        raise SourceError(f"{httpx.URL(url).host} kept asking us to slow down (429)")
