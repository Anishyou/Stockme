"""Company news from Finnhub: headline and summary of each item, not the whole article.

Written from Finnhub's documentation, without ever having seen a real answer. What
follows from that is in docs/specs/013-news.md.
"""

import logging
import re
from collections import defaultdict
from collections.abc import AsyncIterator
from dataclasses import dataclass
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
# Seconds. Meant for 60 requests a minute on the free plan. That is an assumption to check
# with a key, because Finnhub's public files do not name the limit.
PAUSE = 1.1
# The same words later than this are a new story, such as next quarter's dividend.
SAME_STORY = timedelta(days=1)
LONGEST_PUBLISHER = 100
SYMBOL = re.compile(r"[A-Z0-9]+(\.[A-Z]+)?")
# Their odds are a market price for the very question that the judges answer, and judges
# must never see one.
PREDICTION_MARKET = re.compile(
    r"polymarket|kalshi|predictit|(prediction|betting)([\s_\-\u2010\u2011]|%20)*market",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Item:
    document: Document
    publisher: str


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

        found: list[_Item] = []
        unusable = others = betting = future = 0
        for raw in answer:
            item = await _read(raw)
            if item is None:
                unusable += 1
            elif _is_about_others(raw.get("related"), company.ticker):
                others += 1
            elif _names_prediction_market(item.document):
                betting += 1
            elif item.document.published_at > now:
                # Left for a later collection. If it were stored now, an edit would be dated
                # when it is fetched, and so reach a run before the item's own time.
                future += 1
            elif item.document.published_at > since:
                found.append(item)
        documents = _without_copies(found, known)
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


async def _read(raw: Any) -> _Item | None:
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
    return _Item(document, publisher) if document else None


async def _plain(value: Any) -> str:
    return await plain_text(value) if isinstance(value, str) else ""


def _without_copies(found: list[_Item], known: frozenset[str]) -> list[Document]:
    """One item for each id, and one for each story that a publisher sent twice."""
    # If an id comes twice, the same one has to win every time. Otherwise each collection
    # would store the other text as an edit.
    by_id: dict[str, _Item] = {}
    for item in sorted(found, key=lambda i: _rank(i.document)):
        by_id[item.document.source_id] = item

    # What is stored already always stays, so that none of its edits is lost. Of the rest,
    # the oldest copy does.
    order = sorted(
        by_id.values(), key=lambda i: (i.document.source_id not in known, i.document.published_at)
    )
    told: defaultdict[tuple[str, str], list[datetime]] = defaultdict(list)
    documents = []
    for item in order:
        document = item.document
        # The text names the publisher. Without one, nobody knows whether it is the same.
        times = told[document.title, document.text] if item.publisher else []
        if document.source_id not in known and any(
            abs(document.published_at - time) < SAME_STORY for time in times
        ):
            continue
        times.append(document.published_at)
        documents.append(document)
    return sorted(documents, key=lambda document: document.published_at)


def _rank(document: Document) -> tuple[datetime, str, str, str]:
    return document.published_at, document.text, document.title, document.url


def _names_prediction_market(document: Document) -> bool:
    """Looks at everything that would reach a prompt."""
    shown = (document.title, document.url, document.text)
    return any(PREDICTION_MARKET.search(part) for part in shown)


def _is_about_others(related: Any, ticker: str) -> bool:
    """Only if it names nothing but symbols, and not ours. When in doubt, the item stays."""
    if not isinstance(related, str):
        return False
    # Some write BRK-B, others BRK.B.
    names = [name.strip().replace("-", ".") for name in related.split(",")]
    return ticker.replace("-", ".") not in names and all(SYMBOL.fullmatch(name) for name in names)
