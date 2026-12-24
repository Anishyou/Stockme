"""Company news from Finnhub: headline and summary of each item, not the whole article.

Written from Finnhub's documentation, without ever having seen a real answer. What
follows from that is in docs/specs/013-news.md.
"""

import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, Self

from stockme.config import Settings
from stockme.models import Company, Country
from stockme.sources.base import filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.documents import Document, DocumentSource, tidy
from stockme.sources.html import plain_text
from stockme.sources.models import Kind

log = logging.getLogger(__name__)

HOST = "finnhub.io"
PAUSE = 1.1  # Seconds. The free plan allows 60 requests a minute.
# The same headline later than this is a new story, such as next quarter's dividend.
SAME_STORY = timedelta(days=1)
SYMBOL = re.compile(r"[A-Z0-9]+(\.[A-Z]+)?")


class FinnhubNews(DocumentSource):
    name = "finnhub-news"
    needs = "FINNHUB_API_KEY"
    # Finnhub's documentation: "only available for North American companies". The bare
    # ticker of a German one can belong to somebody else there: DTE is a US utility.
    countries = frozenset({Country.US})
    daily = True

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
        answer = await self._site.json(
            f"https://{HOST}/api/v1/company-news",
            {
                "symbol": company.ticker,
                "from": f"{since.astimezone(UTC):%Y-%m-%d}",
                "to": f"{datetime.now(UTC):%Y-%m-%d}",
            },
        )
        if not isinstance(answer, list):
            raise SourceError(f"{HOST} sent something other than a list of news")

        found: list[tuple[str, Document]] = []
        unusable = others = repeated = 0
        for item in answer:
            document = await _read(item)
            if document is None:
                unusable += 1
            elif _is_about_others(item.get("related"), company.ticker):
                others += 1
            elif document.published_at > since:
                found.append((_publisher(item), document))

        # The oldest copy of a story is the one that stays, today and on every later day.
        found.sort(key=lambda entry: entry[1].published_at)
        told: dict[tuple[str, str], datetime] = {}
        for publisher, document in found:
            story = publisher.casefold(), document.title.casefold()
            if story in told and document.published_at - told[story] < SAME_STORY:
                repeated += 1
                continue
            told[story] = document.published_at
            yield document
        if unusable or others or repeated:
            log.warning(
                "%s, company %s: of %d items, left out %d that are not usable, %d about "
                "other companies and %d repeated",
                *(self.name, company.id, len(answer), unusable, others, repeated),
            )


async def _read(item: Any) -> Document | None:
    """None for an item that cannot be stored. Any field may be missing or of another type."""
    if not isinstance(item, dict):
        return None
    number, seconds, headline = item.get("id"), item.get("datetime"), item.get("headline")
    if type(number) not in (int, str) or type(seconds) is not int or not isinstance(headline, str):
        return None
    try:
        published_at = datetime.fromtimestamp(seconds, UTC)
    except (ValueError, OverflowError, OSError):  # Such as milliseconds.
        return None
    headline = await plain_text(headline)
    summary = item.get("summary")
    text = (await plain_text(summary) if isinstance(summary, str) else "") or headline
    if publisher := _publisher(item):
        text += f"\n\nPublisher: {publisher}"
    # Checked here already, so that a copy without an address does not count as the
    # first one of its story.
    return tidy(Document(str(number), Kind.NEWS, headline, item.get("url", ""), text, published_at))


def _publisher(item: dict[str, Any]) -> str:
    name = item.get("source")
    return " ".join(name.split()) if isinstance(name, str) else ""


def _is_about_others(related: Any, ticker: str) -> bool:
    """Only if it names nothing but symbols, and not ours. When in doubt, the item stays."""
    if not isinstance(related, str):
        return False
    names = [name.strip() for name in related.split(",")]
    return ticker not in names and all(SYMBOL.fullmatch(name) for name in names)
