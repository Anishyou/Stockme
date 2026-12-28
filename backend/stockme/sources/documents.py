"""Documents that agents may read: how they come in, and which of them a run gets."""

import logging
from abc import abstractmethod
from collections import defaultdict
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from sqlalchemy import func, literal, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory
from stockme.forecasting.answers import storable
from stockme.models import Company, EarningsEvent, ReportMark
from stockme.sources.base import Source
from stockme.sources.models import Kind, SourceDocument
from stockme.sources.names import names_company
from stockme.sources.own_reports import (
    FARTHEST,
    NO_ROOM,
    ONLY_ONE,
    ONLY_ONE_OF_ITS_KIND,
    SHORTEST,
    OwnReport,
    continues,
    form_of,
    is_own_statement,
    is_title_of_results,
    is_whole,
    pick_two,
)
from stockme.sources.price_history import PastPrices, price_history

log = logging.getLogger(__name__)

# For a company without an earlier report here. A little more than a quarter,
# since annual reports take longer than the others.
WINDOW_WITHOUT_REPORT = timedelta(days=120)

# The report itself often comes minutes before the time that its event names, or on
# the evening before. It is the most important document until the next one.
BEFORE_REPORT = timedelta(days=2)

# The report before that one, for the agent that compares the two. Sources that send a company's
# own reports fetch those from this much earlier, and nothing else from that time.
EARLIER_REPORT = FARTHEST

# How much a run gets, in bytes of UTF-8 with titles and addresses. The budget
# reserves one token for each byte, so this fits the default budget at up to about
# $5 per million tokens. Each kind has its own share, because a large company has
# enough news in a week to push out every filing. A company's own statement of its results counts
# as a filing, whatever it came with. The report before it has to fit into what is left of both.
SHARES = {Kind.FILING: 240_000, Kind.NEWS: 60_000}

# So much of the news is simply the newest. Without it, a company that is often in titles would
# lose this morning's story to one of last month, only because it is called something else there.
FRESH_NEWS = SHARES[Kind.NEWS] // 3

# The same words later than this are a new story, such as next quarter's dividend.
SAME_STORY = timedelta(days=1)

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

        Nothing older gets into a run, except the company's own report before its last one. Those
        may be up to EARLIER_REPORT older, if that takes no further request. `known` holds the
        ids that are stored already: skip them if their text can never change, otherwise yield
        them again.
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


@dataclass(frozen=True)
class _Found(Stored):
    """With what decides whether and how a run gets it."""

    kind: str
    source: str
    source_id: str
    first_published_at: datetime
    changed_at: datetime | None = None  # When other words than the first ones were stored.


@dataclass(frozen=True)
class StoredText:
    """What a run reads of a stored document."""

    title: str
    url: str
    published_at: datetime
    text: str


class NothingToRead(StrEnum):
    NOTHING_STORED = "nothing_stored"
    ALL_TOO_LONG = "all_too_long"


@dataclass(frozen=True)
class Choice:
    company_id: int
    since: datetime
    taken: Sequence[Stored]
    left_out: Sequence[Stored]  # For lack of room.
    # Beside the others. About a report, prices alone are no research. A question about the share
    # price can be asked of them, and `prices_can_do` says that this is one.
    history: PastPrices | None = None
    prices_can_do: bool = False
    # The company's two newest reports, for the agent that compares them. The newest one is among
    # those taken. The one before it is not, since old figures could be taken for new ones.
    newest: frozenset[int] = frozenset()
    earlier: Sequence[Stored] = ()
    nothing_to_compare: str | None = (
        None  # Why there are no two. Set exactly if `earlier` is empty.
    )

    @property
    def prices_alone(self) -> bool:
        """Whether the past prices are all that a run would read."""
        return self.prices_can_do and self.history is not None and not self.taken

    @property
    def problem(self) -> NothingToRead | None:
        if self.taken or self.prices_alone:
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


async def choose_documents(
    session: AsyncSession, company_id: int, now: datetime, *, prices_can_do: bool = False
) -> Choice:
    """What a run that starts now may read, newest first and up to the share of each kind.

    If the news do not all fit, a third of their share is for the newest. Then come those with
    the company in their title, then the others.
    """
    since = await relevant_since(session, company_id, now)
    company = await session.scalar(select(Company.name).where(Company.id == company_id)) or ""
    stored, reports = await _look_up(session, company_id, company, now, since - EARLIER_REPORT)
    two = pick_two(reports, since)
    if two in (ONLY_ONE, ONLY_ONE_OF_ITS_KIND):
        # There can be one that is too old to be compared, and then the reason is another.
        _, ever = await _look_up(session, company_id, company, now, None)
        two = pick_two(ever, since)
    earlier = frozenset() if isinstance(two, str) else frozenset(two[1].documents)

    rows = _once_from_all_sources([row for row in stored if row.published_at > since])
    rows = [_with_note(row) for row in rows]
    own = {number for report in reports for number in report.documents}
    news = [row for row in rows if row.kind == Kind.NEWS and row.id not in own]
    fresh = _that_fit(news, FRESH_NEWS)
    # The order stays the same within each group.
    news.sort(key=lambda r: (r.id not in fresh, not names_company(r.title, company)))
    filings = [row for row in rows if row.id in own and row.id not in earlier]
    fits = _that_fit(news, SHARES[Kind.NEWS]) | _that_fit(filings, SHARES[Kind.FILING])

    before = [_with_note(row) for row in stored if row.id in earlier]
    if not isinstance(two, str):
        room = sum(SHARES.values()) - sum(_size(row) for row in rows if row.id in fits)
        if not set(two[0].documents) <= fits or sum(map(_size, before)) > room:
            two = NO_ROOM
    paired = not isinstance(two, str)
    return Choice(
        company_id,
        since,
        taken=[row for row in rows if row.id in fits],
        left_out=[row for row in rows if row.id not in fits and not (paired and row.id in earlier)],
        history=await price_history(session, company_id, now),
        prices_can_do=prices_can_do,
        newest=frozenset() if isinstance(two, str) else frozenset(two[0].documents),
        earlier=before if paired else [],
        nothing_to_compare=two if isinstance(two, str) else None,
    )


async def published_between(
    session: AsyncSession, company_id: int, after: datetime, until: datetime, most: int
) -> list[tuple[StoredText, bool]]:
    """What became public in this time, newest first, each with whether the company itself has
    published it. If there is more than `most`, those go first, then news with the company in
    their title, then the newest.

    An item belongs to the day of its first version, as own statements do for a run. So neither an
    older article with a new text is in here, since nobody knows which part of it is new, nor an
    older statement that is stored once more or only now in full.
    """
    company = await session.scalar(select(Company.name).where(Company.id == company_id)) or ""
    found, reports = await _look_up(session, company_id, company, until, after)
    rows = [row for row in _once_from_all_sources(found) if row.first_published_at > after]
    own = {number for report in reports for number in report.documents}
    by_weight = sorted(rows, key=lambda r: (r.id not in own, not names_company(r.title, company)))
    taken = {row.id for row in by_weight[:most]}
    rows = [_with_note(row) for row in rows if row.id in taken]
    d = SourceDocument
    texts = {
        n: text for n, text in await session.execute(select(d.id, d.text).where(d.id.in_(taken)))
    }
    return [
        (StoredText(row.title, row.url, row.published_at, texts[row.id]), row.id in own)
        for row in rows
    ]


async def _look_up(
    session: AsyncSession, company_id: int, company: str, now: datetime, after: datetime | None
) -> tuple[list[_Found], list[OwnReport]]:
    """What is stored, newest first, and which of it the company itself has published."""
    found = await _load_current(session, company_id, now, after)
    parts: defaultdict[tuple[str, datetime, str], list[int]] = defaultdict(list)
    for row in found:
        if row.kind == Kind.FILING:  # The parts of one share a source and a time.
            parts[row.source, row.first_published_at, form_of(row.title)].append(row.id)
    reports = [
        OwnReport(tuple(numbers), f"{source}: {form}", published_at, is_whole=True)
        for (source, published_at, form), numbers in parts.items()
    ]
    statements = await _own_statements(session, company_id, company, now, found)
    for statement, whole in statements.values():
        reports.append(OwnReport((statement.id,), "statement", statement.published_at, whole))
    found = [statements[row.id][0] if row.id in statements else row for row in found]
    return sorted(found, key=lambda row: row.published_at, reverse=True), reports


async def _load_current(
    session: AsyncSession, company_id: int, now: datetime, after: datetime | None
) -> list[_Found]:
    """The newest version of each document as of now, without its text, newest first."""
    d = SourceDocument
    sizes = [func.octet_length(c).label(f"{c.key}_bytes") for c in (d.title, d.url, d.text)]
    # An edit is dated when it was fetched, which can be days after the article.
    first = func.min(d.published_at).over(partition_by=(d.source, d.source_id))
    # The newest version decides, not the newest date: a first version can carry the
    # end of its day and so be dated later than an edit from the same day.
    current = (
        select(
            *(d.id, d.kind, d.source, d.source_id, d.title, d.url, d.published_at),
            *(first.label("first_published_at"), *sizes),
        )
        .ext(distinct_on(d.source, d.source_id))
        .where(d.company_id == company_id, d.published_at <= now)
        .order_by(d.source, d.source_id, d.version.desc())
        .subquery()
    )
    # The parts of one filing share a time. They were stored from first to last.
    wanted = select(current).order_by(current.c.published_at.desc(), current.c.id)
    if after is not None:
        wanted = wanted.where(current.c.published_at > literal(after))
    return [_Found(**row) for row in (await session.execute(wanted)).mappings()]


async def _own_statements(
    session: AsyncSession, company_id: int, company: str, now: datetime, found: Sequence[_Found]
) -> dict[int, tuple[_Found, bool]]:
    """The company's own statements among these, by the id of their newest version, each with
    whether all of it is stored.

    A run reads the newest version that is a statement, since a source can send one in stages. But
    the item keeps the day on which it was first published: a statement of last quarter that is
    stored again today is no news.
    """
    d = SourceDocument
    stored = d.company_id == company_id, d.published_at <= now
    titles = await session.execute(
        select(d.source, d.source_id, d.title)
        .where(*stored, d.kind == Kind.NEWS, func.octet_length(d.text) >= SHORTEST)
        .distinct()
    )
    # Only the texts of the few are read that a title points to.
    likely = {(source, key) for source, key, title in titles if is_title_of_results(title, company)}
    rows = {(row.source, row.source_id): row for row in found if row.kind == Kind.NEWS}
    wanted = likely & rows.keys()
    if not wanted:
        return {}
    versions: defaultdict[tuple[str, str], list[SourceDocument]] = defaultdict(list)
    for version in await session.scalars(
        select(d).where(*stored, tuple_(d.source, d.source_id).in_(wanted)).order_by(d.version)
    ):
        versions[version.source, version.source_id].append(version)
    statements = {}
    for key, all_of_it in versions.items():
        own = [v for v in all_of_it if is_own_statement(v.title, v.text, company)]
        if own:
            up_to_it = [v for v in all_of_it if v.version <= own[-1].version]
            statement = _as_statement(rows[key], up_to_it)
            statements[rows[key].id] = statement, is_whole(own[-1].text)
    return statements


def _as_statement(row: _Found, versions: Sequence[SourceDocument]) -> _Found:
    """The item as the last of these versions has it, with the day of the first one."""
    version = versions[-1]
    # Without a text, a source has sent the title alone.
    has_changed = any(v.text != v.title and not continues(version.text, v.text) for v in versions)
    return replace(
        row,
        id=version.id,
        title=version.title,
        url=version.url,
        published_at=row.first_published_at,
        title_bytes=len(version.title.encode()),
        url_bytes=len(version.url.encode()),
        text_bytes=len(version.text.encode()),
        changed_at=version.published_at if has_changed else None,
    )


def _with_note(row: _Found) -> _Found:
    """An edit that carries its first day says so. The title goes wherever the document goes: to
    the agents, to every page and into the copy that another run gets."""
    if row.changed_at is None:
        return row
    day = f"{row.changed_at.astimezone(UTC):%-d %b %Y}"
    note = f" (changed since it was published, as stored on {day})"
    title = row.title[: LONGEST_TITLE - len(note)] + note
    return replace(row, title=title, title_bytes=len(title.encode()))


def _size(row: Stored) -> int:
    return row.title_bytes + row.url_bytes + row.text_bytes


def _that_fit(rows: Sequence[Stored], room: int) -> set[int]:
    """The ids of those that fit, taken in the order given."""
    fits = set()
    for row in rows:
        size = _size(row)
        # One that is too long does not keep out the shorter ones after it.
        if size <= room:
            room -= size
            fits.add(row.id)
    return fits


def _once_from_all_sources(rows: Sequence[_Found]) -> list[_Found]:
    """Of an article that two sources have, only the longer text, in the order as before.

    They name different addresses for it, so the title and the time have to tell. Within one
    source this is up to its connector, because the same title can be a new story there.
    """
    told: defaultdict[str, list[_Found]] = defaultdict(list)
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
    session: AsyncSession, choice: Choice, *, with_earlier: bool
) -> list[tuple[StoredText | PastPrices, ReportMark | None]]:
    """The taken ones in full, in the same order, then how the share price moved, and last the
    earlier report. Each with which of the two compared reports it belongs to."""
    earlier = choice.earlier if with_earlier else ()
    newest = choice.newest if with_earlier else frozenset()
    d = SourceDocument
    wanted = [item.id for item in (*choice.taken, *earlier)]
    rows = await session.execute(select(d.id, d.text).where(d.id.in_(wanted)))
    texts = {number: text for number, text in rows}

    def read(item: Stored) -> StoredText:
        return StoredText(item.title, item.url, item.published_at, texts[item.id])

    found: list[tuple[StoredText | PastPrices, ReportMark | None]] = [
        (read(item), ReportMark.NEWEST if item.id in newest else None) for item in choice.taken
    ]
    if choice.history:
        found.append((choice.history, None))
    return found + [(read(item), ReportMark.EARLIER) for item in earlier]
