"""Documents that agents may read: how they come in, and which of them a run gets."""

import logging
from abc import abstractmethod
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory
from stockme.forecasting.answers import storable
from stockme.models import Company, EarningsEvent
from stockme.sources.base import Source
from stockme.sources.models import Kind, SourceDocument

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
class LeftOut:
    title: str
    url: str
    published_at: datetime


@dataclass(frozen=True)
class Choice:
    since: datetime
    taken: Sequence[SourceDocument]
    left_out: Sequence[LeftOut]  # For lack of room.


async def choose_documents(session: AsyncSession, company_id: int, now: datetime) -> Choice:
    """What a run that starts now may read, newest first and up to the share of each kind."""
    since = await relevant_since(session, company_id, now)
    d = SourceDocument
    size = func.octet_length(d.title) + func.octet_length(d.url) + func.octet_length(d.text)
    # The newest version decides, not the newest date: a first version can carry the
    # end of its day and so be dated later than an edit from the same day.
    current = (
        select(d.id, d.kind, d.title, d.url, d.published_at, size.label("size"))
        .ext(distinct_on(d.source, d.source_id))
        .where(d.company_id == company_id, d.published_at <= now)
        .order_by(d.source, d.source_id, d.version.desc())
        .subquery()
    )
    found = await session.execute(
        select(current)
        .where(current.c.published_at > literal(since))
        # The parts of one filing share a time. They were stored from first to last.
        .order_by(current.c.published_at.desc(), current.c.id)
    )
    room = dict(SHARES)
    taken: list[int] = []
    left_out: list[LeftOut] = []
    for row in found:
        kind = Kind(row.kind)
        # One that is too long does not keep out the shorter ones after it.
        if row.size <= room[kind]:
            room[kind] -= row.size
            taken.append(row.id)
        else:
            left_out.append(LeftOut(row.title, row.url, row.published_at))
    documents = {
        document.id: document
        for document in await session.scalars(
            select(SourceDocument).where(SourceDocument.id.in_(taken))
        )
    }
    return Choice(since, [documents[number] for number in taken], left_out)
