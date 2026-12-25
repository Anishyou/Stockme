"""Documents that agents may read: how they come in, and which of them a run gets."""

import logging
import re
import unicodedata
from abc import abstractmethod
from collections import defaultdict
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Row, func, literal, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory
from stockme.forecasting.answers import storable
from stockme.models import Company, EarningsEvent
from stockme.sources.base import Source
from stockme.sources.models import Kind, SourceDocument
from stockme.sources.price_history import PastPrices, price_history

log = logging.getLogger(__name__)

# For a company without an earlier report here. A little more than a quarter,
# since annual reports take longer than the others.
WINDOW_WITHOUT_REPORT = timedelta(days=120)

# The report itself often comes minutes before the time that its event names, or on
# the evening before. It is the most important document until the next one.
BEFORE_REPORT = timedelta(days=2)

# How much a run gets, in bytes of UTF-8 with titles and addresses. The budget
# reserves one token for each byte, so this fits the default budget at up to about
# $5 per million tokens. Each kind has its own share, because a large company has
# enough news in a week to push out every filing.
SHARES = {Kind.FILING: 240_000, Kind.NEWS: 60_000}

# So much of the news is simply the newest. Without it, a company that is often in titles would
# lose this morning's story to one of last month, only because it is called something else there.
FRESH_NEWS = SHARES[Kind.NEWS] // 3

# The same words later than this are a new story, such as next quarter's dividend.
SAME_STORY = timedelta(days=1)

# What titles leave out of a company's name.
LEGAL_FORM = re.compile(r"(,?\s+(group|ag|se|kgaa|inc|corp|co|ltd|plc)\.?)+$", re.IGNORECASE)

# Signs that every publisher writes in its own way.
DASHES = re.compile(r"[\s\-\u2010-\u2015\u2212]+")
APOSTROPHES = re.compile(r"[\u2018\u2019\u02bc]")

LONGEST_ID = 200
LONGEST_TITLE = 300
LONGEST_URL = 2000


@dataclass(frozen=True)
class Document:
    """One item as the source has it now."""

    source_id: str  # The source's own id. It stays the same when the text is edited.
    kind: Kind
    title: str
    url: str
    text: str  # Plain text. For HTML there is plain_text() in html.py.
    published_at: datetime  # When the public could first read it. See end_of_day().


def end_of_day(day: date, zone: str) -> datetime:
    """For a source that only names a day, so that nothing looks older than it is."""
    return datetime.combine(day + timedelta(days=1), time(), ZoneInfo(zone)).astimezone(UTC)


class DocumentSource(Source):
    """A source whose items agents may read."""

    @abstractmethod
    def fetch(
        self, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        """Yields the items published after `since`, each as soon as it is complete.

        Nothing older gets into a run. `known` holds the ids that are stored already:
        skip them if their text can never change, otherwise yield them again.
        """

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        async with sessions() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            since = await relevant_since(session, company.id, now)
            stored = await session.scalars(
                select(SourceDocument.source_id)
                .where(SourceDocument.company_id == company.id, SourceDocument.source == self.name)
                .distinct()
            )
            known = frozenset(stored)
        new = 0
        async for item in self.fetch(company, since, known):
            document = tidy(item)
            if document is None:
                log.warning(
                    "%s: left out an item without a usable id, time, address or text", self.name
                )
            else:
                new += await store(sessions, company.id, self.name, document)
        return new


def tidy(item: Document) -> Document | None:
    """The item as it can be stored, or None if that would make no sense."""
    if item.published_at.tzinfo is None:
        raise ValueError("published_at needs a time zone")
    # Sources send null or a number where a text belongs, whatever the types here say.
    if not all(isinstance(t, str) for t in (item.source_id, item.title, item.text, item.url)):
        return None
    title = " ".join(storable(item.title).split())[:LONGEST_TITLE]
    text = storable(item.text).strip()
    url = storable(item.url).strip()
    if (
        not text
        or not title
        or not item.source_id.strip()
        or len(item.source_id) > LONGEST_ID
        or item.source_id != storable(item.source_id)
        or not url.startswith(("https://", "http://"))
        or len(url) > LONGEST_URL
        # Some sources write 0, which is 1970, for a time that they do not know.
        or not 2000 <= item.published_at.year <= 2100
    ):
        return None
    return replace(item, title=title, text=text, url=url)


async def store(sessions: SessionFactory, company_id: int, source: str, document: Document) -> bool:
    """Adds the item, or its new text beside the old one. False if there is nothing new."""
    async with sessions.begin() as session:
        newest = (
            await session.execute(
                select(SourceDocument.version, SourceDocument.text == document.text)
                .where(
                    SourceDocument.company_id == company_id,
                    SourceDocument.source == source,
                    SourceDocument.source_id == document.source_id,
                )
                .order_by(SourceDocument.version.desc())
                .limit(1)
            )
        ).first()
        version, unchanged = newest or (0, False)
        if unchanged:
            return False
        row = (
            insert(SourceDocument)
            .values(
                company_id=company_id,
                source=source,
                source_id=document.source_id,
                version=version + 1,
                kind=document.kind,
                title=document.title,
                url=document.url,
                text=document.text,
                # A trigger dates a later version, and fetched_at in any case.
                published_at=None if version else document.published_at,
            )
            # Somebody else may be collecting the same at this moment.
            .on_conflict_do_nothing(constraint="uq_source_documents_version")
            .returning(SourceDocument.id)
        )
        return await session.scalar(row) is not None


async def relevant_since(session: AsyncSession, company_id: int, now: datetime) -> datetime:
    """Shortly before the company's last report, or a fixed time ago if none is known."""
    last = await session.scalar(
        select(func.max(EarningsEvent.report_at)).where(
            EarningsEvent.company_id == company_id, EarningsEvent.report_at <= now
        )
    )
    return last - BEFORE_REPORT if last else now - WINDOW_WITHOUT_REPORT


@dataclass(frozen=True)
class Stored:
    """A stored document without its text, which can be long."""

    id: int
    title: str
    url: str
    published_at: datetime
    title_bytes: int
    url_bytes: int
    text_bytes: int


class NothingToRead(StrEnum):
    NOTHING_STORED = "nothing_stored"
    ALL_TOO_LONG = "all_too_long"


@dataclass(frozen=True)
class Choice:
    company_id: int
    since: datetime
    taken: Sequence[Stored]
    left_out: Sequence[Stored]  # For lack of room.
    # Beside the others and not counted as something to read: prices alone are no research.
    history: PastPrices | None = None

    @property
    def problem(self) -> NothingToRead | None:
        if self.taken:
            return None
        return NothingToRead.ALL_TOO_LONG if self.left_out else NothingToRead.NOTHING_STORED

    @property
    def refusal(self) -> str | None:
        """Why a run cannot start with these, or None if there is something to read."""
        if self.problem is None:
            return None
        since = f"{self.since.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
        if self.problem is NothingToRead.ALL_TOO_LONG:
            return (
                f"All documents stored since {since} are too long for a run. "
                "Send shorter ones with the request"
            )
        return (
            f"No stored document of this company was published since {since}. Collect some "
            f"with POST /api/companies/{self.company_id}/collect or send them with the request"
        )


async def choose_documents(session: AsyncSession, company_id: int, now: datetime) -> Choice:
    """What a run that starts now may read, newest first and up to the share of each kind.

    If the news do not all fit, a third of their share is for the newest. Then come those with
    the company in their title, then the others.
    """
    since = await relevant_since(session, company_id, now)
    rows = await _published(session, company_id, since, now)
    company = await session.scalar(select(Company.name).where(Company.id == company_id))
    news = [row for row in rows if row.kind == Kind.NEWS]
    fresh = _that_fit(news, FRESH_NEWS)
    # The order stays the same within each group.
    news.sort(key=lambda r: (r.id not in fresh, not _names_company(r.title, company or "")))
    filings = [row for row in rows if row.kind == Kind.FILING]
    fits = _that_fit(news, SHARES[Kind.NEWS]) | _that_fit(filings, SHARES[Kind.FILING])
    taken: list[Stored] = []
    left_out: list[Stored] = []
    for row in rows:
        fields = dict(row._mapping)
        del fields["source"], fields["first_published_at"], fields["kind"]
        (taken if row.id in fits else left_out).append(Stored(**fields))
    return Choice(company_id, since, taken, left_out, await price_history(session, company_id, now))


async def published_between(
    session: AsyncSession, company_id: int, after: datetime, until: datetime, most: int
) -> Sequence[SourceDocument]:
    """What became public in this time, in the order of `choose_documents`. If there is more than
    `most`, filings go first, then news with the company in their title, then the newest.

    Without older articles that only got a new text in this time: nobody knows which part of it
    is new.
    """
    found_rows = await _published(session, company_id, after, until)
    rows = [row for row in found_rows if row.first_published_at > after]
    company = await session.scalar(select(Company.name).where(Company.id == company_id))
    named = {row.id for row in rows if _names_company(row.title, company or "")}
    by_weight = sorted(rows, key=lambda row: (row.kind != Kind.FILING, row.id not in named))
    taken = {row.id for row in by_weight[:most]}
    documents = await session.scalars(select(SourceDocument).where(SourceDocument.id.in_(taken)))
    found = {document.id: document for document in documents}
    return [found[row.id] for row in rows if row.id in taken]


async def _published(
    session: AsyncSession, company_id: int, after: datetime, until: datetime
) -> Sequence[Row[Any]]:
    """What is stored from this time, newest first and without the texts, which can be long."""
    d = SourceDocument
    sizes = [func.octet_length(c).label(f"{c.key}_bytes") for c in (d.title, d.url, d.text)]
    # An edit is dated when it was fetched, which can be days after the article.
    first = func.min(d.published_at).over(partition_by=(d.source, d.source_id))
    # The newest version decides, not the newest date: a first version can carry the
    # end of its day and so be dated later than an edit from the same day.
    current = (
        select(
            *(d.id, d.kind, d.source, d.title, d.url, d.published_at),
            *(first.label("first_published_at"), *sizes),
        )
        .ext(distinct_on(d.source, d.source_id))
        .where(d.company_id == company_id, d.published_at <= until)
        .order_by(d.source, d.source_id, d.version.desc())
        .subquery()
    )
    found = await session.execute(
        select(current)
        .where(current.c.published_at > literal(after))
        # The parts of one filing share a time. They were stored from first to last.
        .order_by(current.c.published_at.desc(), current.c.id)
    )
    return _once_from_all_sources(found.all())


def _that_fit(rows: Sequence[Row[Any]], room: int) -> set[int]:
    """The ids of those that fit, taken in the order given."""
    fits = set()
    for row in rows:
        size = row.title_bytes + row.url_bytes + row.text_bytes
        # One that is too long does not keep out the shorter ones after it.
        if size <= room:
            room -= size
            fits.add(row.id)
    return fits


def _names_company(title: str, company: str) -> bool:
    """Capitals count, or every traveller would be Travelers. But adidas can begin a title."""
    name = _one_spelling(LEGAL_FORM.sub("", company.strip()))
    either = "|".join(re.escape(n) for n in (name, name[:1].upper() + name[1:]))
    return re.search(rf"(?<!\w)({either})(?!\w)", _one_spelling(title)) is not None


def _one_spelling(text: str) -> str:
    """Mercedes-Benz is also written with a space, and an accent can be a sign of its own."""
    text = unicodedata.normalize("NFC", text)
    return DASHES.sub(" ", APOSTROPHES.sub("'", text))


def _once_from_all_sources(rows: Sequence[Row[Any]]) -> list[Row[Any]]:
    """Of an article that two sources have, only the longer text, in the order as before.

    They name different addresses for it, so the title and the time have to tell. Within one
    source this is up to its connector, because the same title can be a new story there.
    """
    told: defaultdict[str, list[Row[Any]]] = defaultdict(list)
    for row in sorted(rows, key=lambda row: -row.text_bytes):
        if row.kind != Kind.NEWS:
            continue
        # Without signs and capitals. A title without any letter is nothing to go by.
        words = "".join(filter(str.isalnum, row.title.casefold()))
        if not words or not any(
            row.source != other.source
            and abs(row.first_published_at - other.first_published_at) < SAME_STORY
            for other in told[words]
        ):
            told[words].append(row)
    stays = {row.id for kept in told.values() for row in kept}
    return [row for row in rows if row.kind != Kind.NEWS or row.id in stays]


async def load_documents(
    session: AsyncSession, choice: Choice
) -> Sequence[SourceDocument | PastPrices]:
    """The taken ones in full, in the same order, and last how the share price moved."""
    taken = [item.id for item in choice.taken]
    documents = {
        document.id: document
        for document in await session.scalars(
            select(SourceDocument).where(SourceDocument.id.in_(taken))
        )
    }
    found = [documents[number] for number in taken]
    return [*found, choice.history] if choice.history else found
