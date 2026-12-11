"""Source adapters. Version 1 order: Wikidata, Companies House, Charity Commission,
Electoral Commission, Parliament registers (see docs/plan-v1.md)."""

from .base import Http, Source, SourceError
from .wikidata import Wikidata

__all__ = ["Http", "Source", "SourceError", "Wikidata"]
