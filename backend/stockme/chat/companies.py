"""Finds the companies that a message names, the way people write them."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from stockme.chat.catalogue import CompanyEntry
from stockme.chat.words import COUNTRIES, LEGAL, Token, is_ordinary, tokenize

LONGEST_NAME = 6  # Words of a message that are looked up together.


@dataclass
class Mention:
    """One place in a message. With several candidates, it does not say which one is meant."""

    start: int
    end: int
    candidates: list[CompanyEntry]
    # Only the beginning of a name ("Mercedes"), or a ticker in small letters.
    guessed: bool = False


@dataclass
class Found:
    mentions: list[Mention] = field(default_factory=list)
    countries: set[int] = field(default_factory=set)  # Tokens that decided between candidates.


Index = dict[str, dict[int, CompanyEntry]]


@lru_cache(maxsize=20_000)
def read_name(name: str) -> tuple[tuple[str, ...], int]:
    """Its words, and how many of them are needed. The rest is an ending such as 'SE'."""
    words = [LEGAL.get(token.word, token.word) for token in tokenize(name) if token.word]
    core = len(words)
    while core and (words[core - 1] in LEGAL.values() or words[core - 1] == "and"):
        core -= 1
    return tuple(words), core or len(words)


def find_companies(tokens: Sequence[Token], companies: Iterable[CompanyEntry]) -> Found:
    names, beginnings, tickers, small = (
        defaultdict[str, dict[int, CompanyEntry]](dict) for _ in range(4)
    )
    for company in companies:
        words, core = read_name(company.name)
        for length in range(1, len(words) + 1):
            # "On", "News" and the like only name a company together with its ending.
            if not all(is_ordinary(word) for word in words[:length]) or length > core:
                # Without spaces, so that "JP Morgan" finds "JPMorgan".
                index = names if length >= core else beginnings
                index["".join(words[:length])][company.id] = company
        tickers[company.ticker][company.id] = company
        if not is_ordinary(company.ticker.lower()):
            small[company.ticker.lower()][company.id] = company

    # What is written in full comes first. A guess only counts if nothing else is found.
    found = Found(_search(tokens, names, tickers))
    if not found.mentions:
        found.mentions = _search(tokens, beginnings, {}, guessed=True)
    if not found.mentions:
        found.mentions = _search(tokens, small, {}, guessed=True)
    if found.mentions:
        _use_country(tokens, found)
    return found


def _search(
    tokens: Sequence[Token], names: Index, tickers: Index, *, guessed: bool = False
) -> list[Mention]:
    mentions: list[Mention] = []
    at = 0
    while at < len(tokens):
        end, candidates = _match(tokens, at, names, tickers)
        if not candidates:
            at += 1
            continue
        # Past an ending that the company is not registered with, as in "BMW AG".
        while end < len(tokens) and tokens[end].word in LEGAL:
            end += 1
        mentions.append(Mention(at, end, candidates, guessed))
        at = end
    return mentions


def _match(
    tokens: Sequence[Token], at: int, names: Index, tickers: Index
) -> tuple[int, list[CompanyEntry]]:
    """The companies that share the most words with the message from here on."""
    end, best = at, dict[int, CompanyEntry]()
    joined, ordinary = "", True
    for place in range(at, min(at + LONGEST_NAME, len(tokens))):
        token = tokens[place]
        if not token.word:
            break
        for word in (token.owner, token.word):
            known = names.get(joined + LEGAL.get(word, word))
            # "A" and "on" are not "Aon", while "on" and "holding" are "On Holding".
            by_chance = place > at and word not in LEGAL and ordinary and is_ordinary(word)
            if known and not by_chance:
                end, best = place + 1, known
        joined += LEGAL.get(token.word, token.word)
        ordinary = ordinary and is_ordinary(token.word)
    token = tokens[at]
    if token.ticker and (token.marked or not is_ordinary(token.word)):
        listed = tickers.get(token.ticker, {})
        ticker_end = at + token.ticker_tokens
        if listed and ticker_end >= end:
            best = {**best, **listed} if ticker_end == end else listed
            end = ticker_end
    return end, list(best.values())


def _use_country(tokens: Sequence[Token], found: Found) -> None:
    """'SAP US' or 'the German one' decides between companies that are written alike."""
    for place, token in enumerate(tokens):
        country = "DE" if token.raw == "DE" else COUNTRIES.get(token.word)
        if country is None or any(m.start <= place < m.end for m in found.mentions):
            continue
        for mention in found.mentions:
            if there := [c for c in mention.candidates if c.country == country]:
                mention.candidates = there
                found.countries.add(place)


def similar(words: Iterable[str], companies: Iterable[CompanyEntry]) -> list[CompanyEntry]:
    """Those with one of these words in their name, to ask "Did you mean ...?"."""
    unknown = {word for word in words if not is_ordinary(word)}
    return [c for c in companies if unknown.intersection(read_name(c.name)[0])]
