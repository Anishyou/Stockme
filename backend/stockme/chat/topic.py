"""What a message wants forecast: a share and how far ahead, or an earnings report.

This part of a message is read first and taken out. What is left goes to understand.py, which
still has to understand every word of it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from itertools import product

from stockme.chat.companies import Mention
from stockme.chat.understand import Refused
from stockme.chat.words import (
    BEAT_SIGNS,
    PRICE_SIGNS,
    SHARE_SIGNS,
    TIME_WORDS,
    UP_SIGNS,
    Token,
    plain,
)
from stockme.models import Horizon, SubjectKind

SPAN_NAMES = {
    Horizon.WEEK: "in a week",
    Horizon.MONTH: "in a month",
    Horizon.QUARTER: "in three months",
}
THREE_SPANS = (
    "I can look a week, a month or three months ahead. Write for example "
    '"in a week", "in a month" or "in three months".'
)
ONE_SPAN = "One run looks only one time span ahead, so which one?"
NOT_BOTH = (
    "An earnings forecast is about the next report and has no time span, while a forecast of the "
    'share price has one. So which one? Write for example "SAP earnings" or "SAP in a month".'
)
NEXT_QUARTER = (
    'Is "next quarter" the next report, or the share price in three months? Write "earnings" or '
    '"in three months".'
)


@dataclass(frozen=True)
class About:
    """What a draft is about, besides the number of a report."""

    kind: SubjectKind = SubjectKind.EARNINGS
    company_id: int | None = None
    horizon: Horizon = Horizon.WEEK


@dataclass
class Topic:
    kind: SubjectKind | None = None  # None: the message does not say.
    horizon: Horizon | None = None
    # What is left of the message, with the places of the companies and countries in it.
    tokens: list[Token] = field(default_factory=list)
    mentions: list[Mention] = field(default_factory=list)
    countries: set[int] = field(default_factory=set)


AMOUNTS = {
    Horizon.WEEK: ("a week", "one week", "1 week", "7 days", "seven days"),
    Horizon.MONTH: ("a month", "one month", "1 month"),
    Horizon.QUARTER: (
        *("three months", "3 months", "three month", "3 month"),
        *("a quarter", "one quarter", "1 quarter"),
    ),
}
BARE = {Horizon.WEEK: "week", Horizon.MONTH: "month", Horizon.QUARTER: "quarter"}
BEFORE = ("", "in ", "over ", "within ", "for ", "during ")


def _spans() -> dict[tuple[str, ...], Horizon]:
    found = {}
    for horizon, listed in AMOUNTS.items():
        for before, soon, amount, behind in product(
            BEFORE, ("", "next ", "coming "), listed, ("", " ahead", " from now")
        ):
            found[f"{before}{soon}{amount}{behind}"] = horizon
        for before, soon in product(BEFORE, ("next ", "coming ")):
            found[f"{before}{soon}{BARE[horizon]}"] = horizon
    del found["next quarter"], found["for next quarter"]  # That is a report.
    return {tuple(phrase.split()): horizon for phrase, horizon in found.items()}


SPANS = _spans()


def _phrases(signs: list[str]) -> set[tuple[str, ...]]:
    return {tuple(map(plain, sign.split())) for sign in signs}


SHARE, PRICE, UP, BEAT = map(_phrases, (SHARE_SIGNS, PRICE_SIGNS, UP_SIGNS, BEAT_SIGNS))
# "Add 2 judges this week" is about the team, while "SAP this week" is no span to ask about.
NOW = {("this", "week"), ("this", "month"), ("today",)}
REPORT = {"earnings", "report", "reports"}
LONGEST = max(map(len, [*SPANS, *SHARE, *UP, *BEAT]))
OPENERS = {plain(word) for word in ("will", "is", "are", "does", "if", "whether")}
# With one of these around it, a message says what to forecast and nothing else.
ONLY_THE_TOPIC = re.compile(
    "(?:(?:and|no|ok|okay|now) )?(?:(?:what about|how about|make it|use|with|try|research|"
    "forecast|predict|analyse|analyze) ?)?"
    "(?:(?:next )?(?:earnings|report)(?: report)?|stock|shares)?(?: ?instead)?(?: ?please)?"
)


def read_topic(
    tokens: Sequence[Token], mentions: Sequence[Mention], countries: set[int], page: SubjectKind
) -> Topic:
    """Raises Refused if it can mean two things. `page` is the kind that is chosen already."""
    named = {place for mention in mentions for place in range(mention.start, mention.end)}
    taken: set[int] = set()
    horizons: list[Horizon] = []
    asks_beat = False
    # Places of words about a share: its price, and where it goes.
    prices: set[int] = set()
    moves: set[int] = set()
    names_share = False
    now: set[int] = set()
    at = 0
    while at < len(tokens):
        words = _words_from(tokens, at, named)
        for length in range(len(words), 0, -1):
            phrase = words[:length]
            if phrase in SPANS:
                horizons.append(SPANS[phrase])
            # "The judges go up to 7" is about the team.
            elif phrase in UP and _word(tokens, at + length) not in ("to", "by"):
                moves |= set(range(at, at + length))
            elif phrase in SHARE or phrase in PRICE:
                prices |= set(range(at, at + length))
                names_share |= phrase in SHARE
            elif phrase in BEAT:
                asks_beat = True
            elif phrase in NOW:
                now |= set(range(at, at + length))
            else:
                continue
            taken |= set(range(at, at + length))
            at += length
            break
        else:
            at += 1

    asks = any(token.word in OPENERS for token in tokens)
    # "Is the price ok?" can be about the run, and "climb" alone about anything. So a share needs
    # its company, a span, its name, or a whole question such as "will it go up?"
    if mentions or horizons:
        for_share = bool(horizons or prices or moves)
    else:
        for_share = bool(moves) if asks else names_share
    if not for_share:
        taken -= prices | moves
    if (mentions or for_share) and now:
        raise Refused(THREE_SPANS)
    left = [place for place in range(len(tokens)) if place not in taken and place not in named]
    if any(tokens[place].word in TIME_WORDS for place in left):
        raise Refused(THREE_SPANS)
    if len(set(horizons)) > 1:
        raise Refused(ONE_SPAN)
    for_report = asks_beat or any(tokens[place].word in REPORT for place in left)
    if for_share and for_report:
        raise Refused(NOT_BOTH)
    if not (for_share or for_report):
        if page is SubjectKind.PRICE and any(
            _word(tokens, place) == "next" and _word(tokens, place + 1) == "quarter"
            for place in left
        ):
            raise Refused(NEXT_QUARTER)
        kept = [place for place in range(len(tokens)) if place not in now]
        return Topic(None, None, [tokens[place] for place in kept], list(mentions), countries)

    # "Will SAP go up?" is a question that a forecast answers, and "SAP in a month?" a request.
    if (for_share and prices | moves) or asks_beat:
        first = next((place for place in left if tokens[place].word), -1)
        for place in left:
            behind_a_verb = _word(tokens, place - 1) in ("forecast", "predict", "research")
            if tokens[place].word in OPENERS and (place == first or behind_a_verb):
                taken.add(place)
                break
    if left and left[-1] == len(tokens) - 1 and tokens[-1].raw == "?":
        taken.add(len(tokens) - 1)

    kind = SubjectKind.PRICE if for_share else SubjectKind.EARNINGS
    topic = Topic(kind, horizons[0] if horizons else None)
    kept = [place for place in range(len(tokens)) if place not in taken]
    rest = " ".join(tokens[place].word for place in kept if tokens[place].word)
    if not mentions and ONLY_THE_TOPIC.fullmatch(rest):
        return topic
    now_at = {place: number for number, place in enumerate(kept)}
    topic.tokens = [tokens[place] for place in kept]
    topic.mentions = [
        replace(mention, start=now_at[mention.start], end=now_at[mention.end - 1] + 1)
        for mention in mentions
    ]
    topic.countries = {now_at[place] for place in countries}
    return topic


def _word(tokens: Sequence[Token], place: int) -> str:
    return tokens[place].word if 0 <= place < len(tokens) else ""


def _words_from(tokens: Sequence[Token], at: int, named: set[int]) -> tuple[str, ...]:
    words = []
    for place in range(at, min(at + LONGEST, len(tokens))):
        if place in named or not tokens[place].word:
            break
        words.append(tokens[place].word)
    return tuple(words)
