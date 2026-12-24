"""Data sources. client.py is how they reach the internet, base.py what each looks like,
documents.py what agents may read, collector.py when they are collected."""

from collections.abc import Sequence

from stockme.config import Settings
from stockme.sources.base import Source, filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.collector import Collector, Outcome
from stockme.sources.documents import Document, DocumentSource, end_of_day
from stockme.sources.eodhd_news import EodhdNews
from stockme.sources.eodhd_prices import EodhdPrices
from stockme.sources.finnhub_earnings import FinnhubEarnings
from stockme.sources.finnhub_news import FinnhubNews
from stockme.sources.html import plain_text
from stockme.sources.models import Kind

SOURCES: tuple[type[Source], ...] = (
    FinnhubEarnings,
    FinnhubNews,
    EodhdNews,
    EodhdPrices,
)


def usable_sources(kinds: Sequence[type[Source]], settings: Settings, http: Http) -> list[Source]:
    """Those whose key is set."""
    found = [kind.from_settings(settings, http) for kind in kinds]
    return [source for source in found if source is not None]


__all__ = [
    "SOURCES",
    "Collector",
    "Document",
    "DocumentSource",
    "EodhdNews",
    "EodhdPrices",
    "FinnhubEarnings",
    "Http",
    "Kind",
    "Outcome",
    "Site",
    "Source",
    "SourceError",
    "end_of_day",
    "filled",
    "plain_text",
    "usable_sources",
]
