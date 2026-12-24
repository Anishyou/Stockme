"""Filings of US companies from EDGAR, the public archive of the SEC.

A run has room for much less than a quarterly report holds, and takes the newest
documents first. So each filing is stored in a few parts, the most useful one first,
and never takes so much that the earnings release before it finds no room.
"""

import logging
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Any, Self
from zoneinfo import ZoneInfo

from stockme.config import Settings
from stockme.models import Company, Country
from stockme.sources.base import filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.documents import Document, DocumentSource
from stockme.sources.html import plain_text
from stockme.sources.models import Kind

log = logging.getLogger(__name__)

ARCHIVE = "www.sec.gov"
DATA = "data.sec.gov"
PAUSE = 0.5  # For each host: 4 requests a second together, of the 10 that are allowed.

REPORTS = ("10-K", "10-Q", "10-K/A", "10-Q/A")
CURRENT = ("8-K", "8-K/A")
RESULTS = "2.02"  # The item of an 8-K that announces earnings.

# In bytes. Together they stay below the share of filings in a run, see documents.py.
MOST_OF_REPORT = 140_000
MOST_OF_RESULTS = 80_000
MOST_OF_OTHER = 20_000
MOST_OF_PART = 40_000
SMALLEST_PART = 1_000  # Less room than this is not worth a part.
REAL_SECTION = 1_000  # What is shorter is a line of the table of contents.
CUT = "[The rest of this section is left out here. The address above has all of it]"

# The sections of a report that help a forecast, the most useful one first, with the
# most that each may take. Number and part of the form tell them apart if no title does.
SECTIONS = (
    ("Management's discussion", 80_000, "management.s discussion", ("10-K 7", "10-Q I 2")),
    ("Financial statements and notes", 60_000, "financial statements", ("10-K 8", "10-Q I 1")),
    ("Market risk", 20_000, "quantitative and qualitative", ("10-K 7A", "10-Q I 3")),
    ("Risk factors", 40_000, "risk factors", ("10-K 1A", "10-Q II 1A")),
)
GAP = r"[\s.,:|\u2013\u2014-]"  # Between the parts of a heading, with both long dashes.
PART_LINE = re.compile(rf"part\s+(i{{1,3}}|iv)\b{GAP}*", re.IGNORECASE)
# A sentence such as "Item 1A of our annual report" is not a heading.
ITEM_LINE = re.compile(
    rf"(?i:item)\s+(\d{{1,2}}[A-C]?)\b(?=\s*$|\s*[A-Z.:|\u2013\u2014-]){GAP}*(.*)"
)
LONGEST_HEADING = 250

EVENT_LINE = re.compile(r"item\s+\d\.\d\d", re.IGNORECASE)
SIGNATURE_LINE = re.compile(r"signatures?\W*$", re.IGNORECASE)

ACCEPTED = re.compile(r"^Accepted[\s|]+(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", re.MULTILINE)
NEW_YORK = ZoneInfo("America/New_York")
PAGE = re.compile(r"[\w.-]+\.html?", re.IGNORECASE | re.ASCII)


@dataclass(frozen=True)
class Filing:
    number: str  # Such as 0000789019-24-000118.
    form: str
    folder: str
    page: str  # The file name of the report itself, without its exhibits.
    period: str  # The day on which the quarter ended, or on which an event happened.
    items: str  # Of an 8-K, such as "2.02,9.01".
    filed: date  # The official day, which can be later than the one of acceptance.


@dataclass(frozen=True)
class Section:
    name: str
    url: str
    text: str
    most: int


class Edgar(DocumentSource):
    name = "edgar"
    needs = "SEC_USER_AGENT"
    countries = frozenset({Country.US})
    daily = True

    def __init__(self, site: Site) -> None:
        self._site = site

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        agent = filled(settings.sec_user_agent)
        if agent is None:
            return None
        return cls(http.only({ARCHIVE: PAUSE, DATA: PAUSE}, {"User-Agent": agent}))

    async def fetch(
        self, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        number = await self._company_number(company.ticker)
        answer = await self._site.json(f"https://{DATA}/submissions/CIK{number:010}.json")
        for filing in read_filings(answer, number, since):
            if is_complete(filing, known):
                continue
            index = await self._page(f"{filing.folder}/{filing.number}-index.htm")
            published_at = public_at(index, filing.filed)
            sections = await self._sections(filing, index)
            parts = list(cut(sections, most_of(filing)))
            for place, (title, url, text) in enumerate(parts, start=1):
                yield Document(
                    # With the count, a filing that was only half stored can be told.
                    source_id=f"{filing.number}/{place}of{len(parts)}",
                    kind=Kind.FILING,
                    title=f"{filing.form} for {filing.period}: {title}",
                    url=url,
                    text=text,
                    published_at=published_at,
                )

    async def _company_number(self, ticker: str) -> int:
        listed = await self._site.json(f"https://{ARCHIVE}/files/company_tickers.json")
        wanted = _same_style(ticker)
        try:
            for entry in listed.values():
                if _same_style(entry["ticker"]) == wanted:
                    return int(entry["cik_str"])
        except (AttributeError, KeyError, TypeError, ValueError):
            raise _unexpected() from None
        raise SourceError(f"The SEC lists no company with the ticker {ticker}")

    async def _sections(self, filing: Filing, index: str) -> list[Section]:
        most = most_of(filing)
        url = f"{filing.folder}/{filing.page}"
        text = await self._page(url)
        if filing.form in REPORTS:
            return report_sections(filing.form, url, text)
        event = Section("What happened", url, without_cover(text), most)
        exhibits: list[Section] = []
        for number, page in exhibits_99(index):
            address = f"{filing.folder}/{page}"
            results = RESULTS in filing.items and not exhibits
            name = f"{'Earnings release' if results else 'Exhibit'} (EX-{number})"
            exhibits.append(Section(name, address, await self._page(address), most))
        # The text around an earnings release only says that there is one.
        return [*exhibits, event] if RESULTS in filing.items else [event, *exhibits]

    async def _page(self, url: str) -> str:
        return await plain_text(await self._site.text(url))


def _unexpected() -> SourceError:
    return SourceError("The SEC sent an answer in a form that is not known here")


def _same_style(ticker: str) -> str:
    """Classes of shares are written BRK.B, BRK/B or BRK-B. The SEC uses the last."""
    return re.sub(r"[./ ]", "-", ticker.strip().upper())


def read_filings(answer: Any, company_number: int, since: datetime) -> list[Filing]:
    """Those that may have come after `since`. The list reaches back at least a year."""
    # Whether these times are in UTC, as they claim, or in New York's is not certain. A
    # day more covers both, and a long weekend can lie between acceptance and
    # publication. The exact time comes from the index of the filing.
    earliest = since - timedelta(days=5)
    filings = []
    try:
        recent = answer["filings"]["recent"]
        for number, form, accepted, page, period, day, items in zip(
            recent["accessionNumber"],
            recent["form"],
            recent["acceptanceDateTime"],
            recent["primaryDocument"],
            recent["reportDate"],
            recent["filingDate"],
            recent["items"],
            strict=True,
        ):
            if form not in REPORTS and form not in CURRENT:
                continue
            at = datetime.fromisoformat(accepted)
            if (at if at.tzinfo else at.replace(tzinfo=UTC)) <= earliest:
                continue
            if not re.fullmatch(r"\d{10}-\d\d-\d{6}", number):
                raise _unexpected()
            if not PAGE.fullmatch(page):
                log.warning("edgar: left out filing %s, which is not a web page", number)
                continue
            path = f"Archives/edgar/data/{company_number}/{number.replace('-', '')}"
            folder = f"https://{ARCHIVE}/{path}"
            filed = date.fromisoformat(day)
            filings.append(Filing(number, form, folder, page, period or day, items or "", filed))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise _unexpected() from None
    return filings


def is_complete(filing: Filing, known: frozenset[str]) -> bool:
    """A filing never changes. But a collection can end between two of its parts."""
    first = f"{filing.number}/1of"
    counts = [int(i.removeprefix(first)) for i in known if i.startswith(first)]
    return any(all(f"{filing.number}/{n}of{c}" in known for n in range(1, c + 1)) for c in counts)


def public_at(index: str, filed: date) -> datetime:
    """When the public could first read the filing.

    That is when EDGAR accepted it. But most that are sent after 17:30 in New York are
    accepted at once, dated to the next business day and only published then, at 6:00.
    """
    found = ACCEPTED.search(index)
    if found is None:
        raise _unexpected()
    # In the hour that comes twice in autumn, the later one counts.
    accepted = datetime.fromisoformat(found[1]).replace(tzinfo=NEW_YORK, fold=1)
    opening = datetime.combine(filed, time(6), NEW_YORK)
    return max(accepted.astimezone(UTC), opening.astimezone(UTC))


def exhibits_99(index: str) -> list[tuple[str, str]]:
    """Number and file name of each, from the table of documents in the filing's index."""
    found = []
    for line in index.split("\n"):
        cells = [cell.strip() for cell in line.split("|")]
        for file, kind in pairwise(cells):
            page = PAGE.match(file)
            if page and kind.startswith("EX-99"):
                found.append((kind.removeprefix("EX-"), page[0]))
    return found


def most_of(filing: Filing) -> int:
    if filing.form in REPORTS:
        return MOST_OF_REPORT
    return MOST_OF_RESULTS if RESULTS in filing.items else MOST_OF_OTHER


def without_cover(text: str) -> str:
    """An 8-K from its first item to the signature."""
    lines = text.split("\n")
    start = next((n for n, line in enumerate(lines) if EVENT_LINE.match(line)), 0)
    ends = (n for n, line in enumerate(lines) if n > start and SIGNATURE_LINE.match(line))
    return "\n".join(lines[start : next(ends, None)])


def report_sections(form: str, url: str, text: str) -> list[Section]:
    """The useful sections, or the whole text if the company does not name them as usual."""
    longest: dict[str, str] = {}
    for name, body in _runs(form.removesuffix("/A"), text.split("\n")):
        if name and len(body) > len(longest.get(name, "")):
            longest[name] = body  # The other one is from the table of contents.
    found = [
        Section(name, url, longest[name], most)
        for name, most, _, _ in SECTIONS
        if len(longest.get(name, "")) >= REAL_SECTION
    ]
    main = {SECTIONS[0][0], SECTIONS[1][0]}
    if main & {section.name for section in found}:
        return found
    return [Section("Text", url, text, MOST_OF_REPORT)]


def _runs(form: str, lines: list[str]) -> Iterator[tuple[str | None, str]]:
    """The text between two headings, with the section that the first one names.

    Some companies repeat the heading on each page. That does not start a new one.
    """
    part, name, start = "I", None, 0
    for number, line in enumerate(lines):
        if len(line) > LONGEST_HEADING:
            continue
        rest = line
        if in_part := PART_LINE.match(line):
            part = in_part[1].upper()
            rest = line[in_part.end() :]
        item = ITEM_LINE.match(rest)
        if item is None:
            continue
        title = item[2] or next(iter(lines[number + 1 : number + 2]), "")
        place = f"{form} {item[1]}" if form == "10-K" else f"{form} {part} {item[1]}"
        found = _section_name(title[:LONGEST_HEADING], place)
        if found != name:
            yield name, "\n".join(lines[start:number])
            name, start = found, number
    yield name, "\n".join(lines[start:])


def _section_name(title: str, place: str) -> str | None:
    for name, _, words, _ in SECTIONS:
        if re.match(rf"\W*(\w+\W+){{0,4}}{words}", title, re.IGNORECASE):
            return name
    return next((name for name, _, _, places in SECTIONS if place in places), None)


def cut(sections: list[Section], most: int) -> Iterator[tuple[str, str, str]]:
    """Title, address and text of each part, as far as there is room."""
    for section in sections:
        room = min(section.most, most)
        rest = section.text.strip()
        place = 0
        while rest and (room >= SMALLEST_PART or _size(rest) <= room):
            place += 1
            piece, rest = _split(rest, min(MOST_OF_PART, room))
            room -= _size(piece)
            most -= _size(piece)
            title = f"{section.name}, part {place}" if rest or place > 1 else section.name
            if rest and room < SMALLEST_PART and _size(rest) > room:
                piece = f"{piece}\n{CUT}"
            yield title, section.url, piece


def _split(text: str, most: int) -> tuple[str, str]:
    """At the end of a line, and not inside a table if that can be helped."""
    data = text.encode()
    if len(data) <= most:
        return text, ""
    head = data[:most].decode(errors="ignore")
    ends = [m.start() for m in re.finditer("\n", head) if m.start() > len(head) // 2]
    # Looks at the text and not at its head, whose last line can be cut before its first |.
    outside = [end for end in ends if "|" not in text[end + 1 : _end_of_line(text, end + 1)]]
    end = (outside or ends or [len(head)])[-1]
    return text[:end].rstrip(), text[end:].strip()


def _end_of_line(text: str, start: int) -> int:
    end = text.find("\n", start)
    return len(text) if end < 0 else end


def _size(text: str) -> int:
    return len(text.encode())
