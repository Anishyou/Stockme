"""What a company itself has published about its results, and which two of those to compare.

Plain code decides, never a model. A false match is worse than none: another author's words say
nothing about what the company stopped saying. See docs/specs/039-what-changed.md.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from stockme.sources.names import LEGAL_FORM, name_pattern, one_spelling

# The marks of the services through which companies publish. They stand where the text begins.
_WIRE = re.compile(
    r"/PRNewswire/|/CNW/|\((BUSINESS WIRE|GLOBE NEWSWIRE|ACCESS ?WIRE|ACCESS Newswire)\)"
    r"|\b(EQS|DGAP)-(News|Adhoc|Ad-hoc)\b"
)
_BEGINNING = 2000  # Characters. Highlights and quotes can come first, up to 1,445 of 14 seen.
SHORTEST = 4000  # Characters. The note that results will come is shorter.

_PERIOD = (
    r"(?:quarterly|quarter|q[1-4]|[1-4]q|nine months?|9m|half year|half yearly|first half|"
    r"six months?|h1|full year|fiscal|annual|fy ?\d*)"
)
_PUBLISHES = (
    r"(?:reports|reported|announces|announced|publishes|published|releases|released|delivers|"
    r"delivered|posts|posted|presents|achieves|achieved)"
)
_SAYS_PERIOD = re.compile(rf"\b{_PERIOD}\b", re.IGNORECASE)
_RESULTS = re.compile(r"\b(results?|earnings|statement|report)\b", re.IGNORECASE)
# About the day of the results, only a first look at them, or how much was sold in one month.
_SOMETHING_ELSE = re.compile(
    r"\b(date|dates|schedules?|preliminary|conference call|webcast|to report|sales results|"
    r"deliveries|survey|study|index|meeting)\b",
    re.IGNORECASE,
)
# A statement of results has most of these, and a piece of news about a product none.
_FIGURES = [
    re.compile(words, re.IGNORECASE)
    for words in (
        r"\b(revenues?|sales|business volume)\b",
        r"\b(operating (profit|income|result)|ebitd?a?)\b",
        r"\b(net (income|profit|loss)|profit for the period)\b",
        r"\b(earnings per share|eps|per (diluted )?share)\b",
        r"\b(outlook|guidance)\b",
        r"\bcash flows?\b",
    )
]
_MOST_OF_THEM = 4

# What a source writes where it leaves out the rest.
CUT = "\n[The rest of this article is left out: it is too long]"
_CUT_BY_OTHERS = re.compile(r"\bContinue Reading\W*$", re.IGNORECASE)

# Within these days it is the same report once more, such as a copy or a correction.
SAME_REPORT = timedelta(days=7)
# Between two neighbours. After an annual report in March, the next one can come in April, and
# before one in March the last one in the first days of November.
CLOSEST = timedelta(days=45)
FARTHEST = timedelta(days=135)

NONE_STORED = "No new report of this company is stored"
ONLY_ONE = (
    "Only one report of this company is stored, so there is no earlier one to compare it with"
)
ONLY_ONE_OF_ITS_KIND = (
    "No earlier report of the same kind as the newest one of this company is stored"
)
NOT_NEIGHBOURS = (
    "The two newest stored reports of this company are {} days apart. That is too {} for two "
    "quarters in a row"
)
NOT_WHOLE = "One of the two newest reports of this company is not stored in full"
NO_ROOM = "The two newest reports of this company are too long to be read together"
BY_HAND = "This run read documents that were added by hand. Only stored reports are compared"
NOT_READ_BY_THEM = "The run whose documents this one read was given no two reports to compare"


def is_title_of_results(title: str, company: str) -> bool:
    """Such as "Example Reports Third Quarter Results", and not "Example USA Reports ..."."""
    title = one_spelling(title)
    begins = rf"\s*{name_pattern(company)}(?i:{LEGAL_FORM}*:? (?:{_PUBLISHES}|{_PERIOD}))\b"
    return (
        re.match(begins, title) is not None
        and _SAYS_PERIOD.search(title) is not None
        and _RESULTS.search(title) is not None
        and _SOMETHING_ELSE.search(title) is None
    )


def is_own_statement(title: str, text: str, company: str) -> bool:
    """Whether a piece of news is the company's own statement of its results."""
    return (
        len(text) >= SHORTEST
        and is_title_of_results(title, company)
        and _WIRE.search(text[:_BEGINNING]) is not None
        and sum(figure.search(text) is not None for figure in _FIGURES) >= _MOST_OF_THEM
    )


def is_whole(text: str) -> bool:
    """Of a part, nobody can say what it does not mention any more."""
    return not text.endswith(CUT) and _CUT_BY_OTHERS.search(text) is None


def continues(text: str, before: str) -> bool:
    """Whether a text begins with all that was stored before, so that it holds more of the same
    words and no other ones."""
    return " ".join(text.split()).startswith(" ".join(before.removesuffix(CUT).split()))


@dataclass(frozen=True)
class OwnReport:
    documents: tuple[int, ...]  # The ids of its parts.
    form: str  # Only reports of the same form are compared.
    published_at: datetime  # When its first version came out.
    is_whole: bool


def pick_two(reports: Sequence[OwnReport], since: datetime) -> tuple[OwnReport, OwnReport] | str:
    """The newest one and the one before it, or why there is nothing to compare. An older newest
    one than `since` belongs to the quarter before, which this run is not about."""
    reports = sorted(reports, key=lambda report: report.published_at, reverse=True)
    problem = NONE_STORED
    for form in dict.fromkeys(report.form for report in reports):
        alike = [report for report in reports if report.form == form]
        if alike[0].published_at <= since:
            continue
        found = _neighbours(alike)
        if not isinstance(found, str):
            return found
        if problem == NONE_STORED:  # What the newest one lacks says the most.
            others = len(reports) > len(alike)
            problem = ONLY_ONE_OF_ITS_KIND if found == ONLY_ONE and others else found
    return problem


def _neighbours(alike: Sequence[OwnReport]) -> tuple[OwnReport, OwnReport] | str:
    newest = alike[0]
    before = [r for r in alike if newest.published_at - r.published_at > SAME_REPORT]
    if not before:
        return ONLY_ONE
    apart = newest.published_at - before[0].published_at
    if not CLOSEST <= apart <= FARTHEST:
        days = round(apart / timedelta(days=1))
        return NOT_NEIGHBOURS.format(days, "close together" if apart < CLOSEST else "far apart")
    return (newest, before[0]) if newest.is_whole and before[0].is_whole else NOT_WHOLE


_TIMES = re.compile(
    r"\b(first|second|third|fourth|quarter|months?|nine|six|three|half|q|h|january|february|march|"
    r"april|may|june|july|august|september|october|november|december)\b"
)


def form_of(title: str) -> str:
    """What kind of filing a title names, without its figures and dates."""
    letters = re.sub(r"[\W\d_]+", " ", one_spelling(title).casefold())
    return " ".join(_TIMES.sub(" ", letters).split())
