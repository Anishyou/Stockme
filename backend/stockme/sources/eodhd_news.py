"""News from EODHD with the whole article, for German companies and, without Finnhub, US ones.

See docs/specs/021-eodhd.md, and 030-german-news.md for what came back with a real key.
"""

import hashlib
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Self
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select

from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.models import Company, Country
from stockme.sources.allowance import NOTHING_TODAY, Past, Share, Subject, something_ahead
from stockme.sources.base import Allowance, filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.documents import EARLIER_REPORT, SHARES, Document, DocumentSource, tidy
from stockme.sources.eodhd import HOST, MARKETS, NEEDS, news_share, news_symbol_for, open_site
from stockme.sources.html import plain_text
from stockme.sources.models import Kind
from stockme.sources.news import NewsItem, names_prediction_market, without_copies
from stockme.sources.own_reports import CUT, is_own_statement

log = logging.getLogger(__name__)

# Days. After these, a company comes before those with a report ahead, or it could wait for
# ever: there can always be enough of them to use up every day.
LONGEST_WAIT = 14
# The most that one request returns, newest first. It costs the same as a single item.
MOST_ITEMS = 1000
# Bytes of one article: a quarter of what a run gets. One in fifty is longer.
LONGEST_TEXT = SHARES[Kind.NEWS] // 4
# Of the company's own statement of its results. The outlook can stand anywhere in it, and what
# is missing would look like something that the company no longer says. The longest of 13 real
# ones had 68,000, so this keeps them whole and still leaves room for the one before.
LONGEST_STATEMENT = 100_000
# With more US symbols than this, an item is a list such as "Most active stocks". It costs
# a run much room and says next to nothing about one company.
MOST_SYMBOLS = 10
# What sellers of market studies write in their advertising, and nobody else does. Words such as
# "market forecast" are no sign: news about a company has them as well.
STUDY_ADDED = re.compile(r"has been added to\s+ResearchAndMarkets")
STUDY_SELLER = re.compile(r"^[ \t]*About Precedence Research\b", re.MULTILINE)
# The seller at the end of the title, after a dash or a bar.
STUDY_IN_TITLE = re.compile(r"\bMarket\b.*[—|][^—|]*\b(MarketsandMarkets|DelveInsight)\W*$")
# Parts of a link that say where a reader came from, not which article it is.
TRACKING = ("utm_", "feed_item_type")


type Awaited = Callable[[], Awaitable[Mapping[int, date]]]


class EodhdNews(DocumentSource):
    name = "eodhd-news"
    needs = NEEDS
    countries = frozenset(MARKETS)
    daily = True
    news = True
    without_event = True  # But they come later, see _divide().

    def __init__(
        self, site: Site, share: Share, calls: int, countries: frozenset[Country] = countries
    ) -> None:
        self._site = site
        self._share = share
        self._calls = calls  # What one request counts.
        self.countries = countries
        # Who can use the news after a result now, and since which day. Set from outside.
        self.awaited: Awaited = _nobody

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        site = open_site(settings, http)
        if site is None:
            return None
        countries = cls.countries
        if filled(settings.finnhub_api_key):
            # It has US news without a daily limit. So every call here goes to the others.
            countries -= {Country.US}
        return cls(site, news_share(settings), settings.eodhd_news_calls, countries)

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        async with sessions() as session:
            if company.id in (await self._share.past(session)).refused:
                raise SourceError(NOTHING_TODAY)
        async with self._share.request(sessions, news_symbol_for(company), company, self._calls):
            return await super().collect(company, sessions)

    async def next_up(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> Sequence[Company]:
        now, _ = await self._divide(missing, sessions)
        return now

    async def allowance(self, missing: Sequence[Company], sessions: SessionFactory) -> Allowance:
        _, later = await self._divide(missing, sessions)
        async with sessions() as session:
            spent = await self._share.spent(session)
        return Allowance(
            self._share.calls_per_day, spent, self._calls, [company.name for company in later]
        )

    async def _divide(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> tuple[Sequence[Company], Sequence[Company]]:
        """Who fits into what is left today, and who has to wait, both in their order.

        First those that had no turn for LONGEST_WAIT, then one that waits for the news after a
        result, then those with something ahead, then the others. In each group the longest wait
        comes first.
        """
        companies = {company.id: company for company in missing}
        async with sessions() as session:
            ahead = set(
                await session.scalars(
                    select(Company.id).where(Company.id.in_(companies), something_ahead())
                )
            )
            past = await self._share.past(session)
            fit = await self._share.left(session) // self._calls

        # Of those that never had a turn, the ones with something ahead come first.
        line = past.line(sorted(companies, key=lambda n: n not in ahead))
        after_result = _next_after_result(line, await self._awaited_or_nobody(), past)

        def group(number: Subject) -> int:
            days = past.days_without(number)
            if days is None or days >= LONGEST_WAIT:
                return 0
            if number == after_result:
                return 1
            return 2 if number in ahead else 3

        line = sorted(line, key=group)
        order = [companies[number] for number in line if isinstance(number, int)]
        return order[:fit], order[fit:]

    async def _awaited_or_nobody(self) -> Mapping[int, date]:
        """Forecasts need the news. So a fault in looking back must not stop it for everybody."""
        try:
            return await self.awaited()
        except Exception:
            log.exception("Could not tell which companies wait for the news after a result")
            return {}

    async def fetch(
        self, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        """Yields known items again, because a publisher may change an article."""
        # One request costs the same however far back it goes.
        reports_since = since - EARLIER_REPORT
        now = datetime.now(UTC)
        answer = await self._site.json(
            f"https://{HOST}/api/news",
            {
                "s": news_symbol_for(company),
                "from": f"{reports_since.astimezone(UTC):%Y-%m-%d}",
                "to": f"{now:%Y-%m-%d}",
                "limit": str(MOST_ITEMS),
                "fmt": "json",
            },
        )
        if not isinstance(answer, list):
            raise SourceError(f"{HOST} sent something other than a list of news", 200)

        found: list[NewsItem] = []
        unusable = lists = studies = betting = future = 0
        for raw in answer:
            document, own = await _read(raw, company.name)
            if document is None or self._site.repeats_key(*_texts(raw, document)):
                unusable += 1
            elif _is_list(raw.get("symbols")):
                lists += 1
            elif _sells_a_study(document.title, raw.get("content")):
                studies += 1
            elif names_prediction_market(document):
                betting += 1
            elif document.published_at > now:
                future += 1  # Left for a later collection, see finnhub_news.py.
            elif document.published_at > (reports_since if own else since):
                # Nobody names a publisher here, but the same words are the same story.
                found.append(NewsItem(document, HOST))
        documents = without_copies(found, known)
        repeated = len(found) - len(documents)
        if unusable or lists or studies or betting or future or repeated:
            log.warning(
                "%s, company %s: %d items, of which left out: %d not usable, %d lists of many "
                "companies, %d selling a market study, %d naming a prediction market, %d dated in "
                "the future, %d repeated",
                *(self.name, company.id, len(answer)),
                *(unusable, lists, studies, betting, future, repeated),
            )
        if answer and unusable == len(answer):
            raise SourceError(f"{HOST} sent news, but none that is usable", 200)
        for document in documents:
            yield document


async def _read(raw: Any, company: str) -> tuple[Document | None, bool]:
    """None for an item that cannot be stored. Any field may be missing or of another type.
    And whether it is the company's own statement of its results."""
    nothing = None, False
    if not isinstance(raw, dict):
        return nothing
    written, headline, content, link = (raw.get(f) for f in ("date", "title", "content", "link"))
    if not isinstance(written, str) or not isinstance(headline, str) or not isinstance(link, str):
        return nothing
    published_at = _time(written)
    url = _address(link)
    if published_at is None or url is None:
        return nothing
    title = await plain_text(headline)
    # Paragraphs are separated by line breaks, which mean nothing in HTML.
    words = "<br>".join(content.splitlines()) if isinstance(content, str) else ""
    text = await plain_text(words)
    own = is_own_statement(title, text, company)
    text = _shorten(text, LONGEST_STATEMENT if own else LONGEST_TEXT) or title
    # EODHD sends no id. The link was different for each of the 1,073 items looked at.
    number = hashlib.sha256(url.encode()).hexdigest()
    # Checked here already, so that an item that cannot be stored hides no other one.
    return tidy(Document(number, Kind.NEWS, title, url, text, published_at)), own


def _time(written: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(written)
        if moment.tzinfo is None:
            return None
        if moment.time() == time():
            # Midnight sharp is what a mere date looks like, so the end of that day counts.
            moment += timedelta(days=1)
        return moment.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _address(link: str) -> str | None:
    """The link as EODHD gives it, without what only says where a reader came from."""
    try:
        # Only this one is undone. In a link, "&copy=2" is a value and no copyright sign.
        parts = urlsplit(link.replace("&amp;", "&").strip())
        query = "&".join(p for p in parts.query.split("&") if not p.startswith(TRACKING))
        url = urlunsplit(parts._replace(query=query, fragment=""))
        url.encode()
    except ValueError:  # Also for characters that cannot be encoded.
        return None
    return url


def _shorten(text: str, longest: int) -> str:
    if len(text.encode(errors="replace")) <= longest:
        return text
    kept = text.encode(errors="replace")[: longest - len(CUT)]
    return kept.decode(errors="ignore").rstrip() + CUT


def _is_list(symbols: Any) -> bool:
    if not isinstance(symbols, list):
        return False
    # Counted in one country only, because each company comes with all its listings.
    return len({s for s in symbols if isinstance(s, str) and s.endswith(".US")}) > MOST_SYMBOLS


def _sells_a_study(title: str, content: Any) -> bool:
    """Looks at the text as it came, because a long one is cut and the seller is named last."""
    if STUDY_IN_TITLE.search(title):
        return True
    if not isinstance(content, str):
        return False
    # Advertising begins with it, within the first 9% of all 252 seen. Further on, it can be a
    # quote in a real article.
    added = STUDY_ADDED.search(content)
    if added and added.start() < len(content) / 5:
        return True
    return STUDY_SELLER.search(content) is not None


def _texts(raw: dict[str, Any], document: Document) -> list[str]:
    """As it came and as it would be stored: a long article may be cut within a key."""
    came = [raw.get(field) for field in ("title", "content", "link")]
    return [document.title, document.url, document.text, *(t for t in came if isinstance(t, str))]


async def _nobody() -> Mapping[int, date]:
    return {}


def _next_after_result(
    line: Sequence[Subject], awaited: Mapping[int, date], past: Past
) -> Subject | None:
    """The one that waits since the earliest day. One a day, so that many results at once do not
    take every turn from the others. A failed turn counts as well, or it would stay in front."""
    if any(past.had_turn_since(number, past.today) for number in awaited):
        return None
    waiting = [
        number
        for number in line
        if isinstance(number, int)
        and number in awaited
        and not past.had_turn_since(number, awaited[number])
    ]
    return min(waiting, key=lambda number: awaited[number], default=None)
