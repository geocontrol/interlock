"""Source adapters. Version 1 order: Wikidata, Companies House, Charity Commission,
Electoral Commission, Parliament registers (see docs/plan-v1.md)."""

from .base import Http, NotFound, Source, SourceError
from .charity_commission import CharityCommission
from .companies_house import CompaniesHouse
from .electoral_commission import ElectoralCommission
from .parliament import Parliament
from .wikidata import Wikidata

__all__ = ["CharityCommission", "CompaniesHouse", "ElectoralCommission", "Http", "NotFound", "Parliament", "Source", "SourceError", "Wikidata"]
