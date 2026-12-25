"""Company news from Finnhub: headline and summary of each item, not the whole article.

Written from Finnhub's documentation, without ever having seen a real answer. What
follows from that is in docs/specs/013-news.md.
"""

import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Self

from stockme.config import Settings
from stockme.models import Company, Country
from stockme.sources.base import filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.documents import Document, DocumentSource, tidy
from stockme.sources.html import plain_text
from stockme.sources.models import Kind
from stockme.sources.news import NewsItem, names_prediction_market, without_copies

log = logging.getLogger(__name__)

HOST = "finnhub.io"
# Seconds. Meant for 60 requests a minute on the free plan. That is an assumption to check
# with a key, because Finnhub's public files do not name the limit.
PAUSE = 1.1
LONGEST_PUBLISHER = 100
SYMBOL = re.compile(r"[A-Z0-9]+(\.[A-Z]+)?")


class FinnhubNews(DocumentSource):
    name = "finnhub-news"
    needs = "FINNHUB_API_KEY"
    # Finnhub's documentation: "only available for North American companies". The bare
    # ticker of a German one can belong to somebody else there: DTE is a US utility.
    countries = frozenset({Country.US})
    daily = True
    news = True

    def __init__(self, site: Site) -> None:
        self._site = site

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        key = filled(settings.finnhub_api_key)
        return cls(http.only({HOST: PAUSE}, {"X-Finnhub-Token": key})) if key else None

    async def fetch(
        self, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        """Yields known items again, because a publisher may change a summary."""
        now = datetime.now(UTC)
        answer = await self._site.json(
            f"https://{HOST}/api/v1/company-news",
            {
                "symbol": company.ticker,
                "from": f"{since.astimezone(UTC):%Y-%m-%d}",
                "to": f"{now:%Y-%m-%d}",
            },
        )
        if not isinstance(answer, list):
            raise SourceError(f"{HOST} sent something other than a list of news")

        found: list[NewsItem] = []
        unusable = others = betting = future = 0
        for raw in answer:
            item = await _read(raw)
            if item is None:
                unusable += 1
            elif _is_about_others(raw.get("related"), company.ticker):
                others += 1
            elif names_prediction_market(item.document):
                betting += 1
            elif item.document.published_at > now:
                # Left for a later collection. If it were stored now, an edit would be dated
                # when it is fetched, and so reach a run before the item's own time.
                future += 1
            elif item.document.published_at > since:
                found.append(item)
        documents = without_copies(found, known)
        repeated = len(found) - len(documents)
        if unusable or others or betting or future or repeated:
            log.warning(
                "%s, company %s: %d items, of which left out: %d not usable, %d about other "
                "companies, %d naming a prediction market, %d dated in the future, %d repeated",
                *(self.name, company.id, len(answer)),
                *(unusable, others, betting, future, repeated),
            )
        if answer and unusable + others == len(answer):
            # Such as times in another unit. It must not look like a day without news.
            raise SourceError(f"{HOST} sent news, but none that is usable and about this company")
        for document in documents:
            yield document


async def _read(raw: Any) -> NewsItem | None:
    """None for an item that cannot be stored. Any field may be missing or of another type."""
    if not isinstance(raw, dict):
        return None
    number, seconds, headline = raw.get("id"), raw.get("datetime"), raw.get("headline")
    if type(number) not in (int, str) or type(seconds) is not int or not isinstance(headline, str):
        return None
    try:
        published_at = datetime.fromtimestamp(seconds, UTC)
    except (ValueError, OverflowError, OSError):  # Such as milliseconds.
        return None
    title = await plain_text(headline)
    text = await _plain(raw.get("summary")) or title
    publisher = " ".join((await _plain(raw.get("source"))).split())[:LONGEST_PUBLISHER].strip()
    if publisher:
        text += f"\n\nPublisher: {publisher}"
    # Checked here already, so that an item that cannot be stored hides no other one.
    document = tidy(Document(str(number), Kind.NEWS, title, raw.get("url", ""), text, published_at))
    return NewsItem(document, publisher) if document else None


async def _plain(value: Any) -> str:
    return await plain_text(value) if isinstance(value, str) else ""


def _is_about_others(related: Any, ticker: str) -> bool:
    """Only if it names nothing but symbols, and not ours. When in doubt, the item stays."""
    if not isinstance(related, str):
        return False
    # Some write BRK-B, others BRK.B.
    names = [name.strip().replace("-", ".") for name in related.split(",")]
    return ticker.replace("-", ".") not in names and all(SYMBOL.fullmatch(name) for name in names)
