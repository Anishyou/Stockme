"""Finds the companies that a message names, the way people write them."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from stockme.chat.catalogue import CompanyEntry
from stockme.chat.words import AMERICAN, GERMAN, LEGAL, Token, is_ordinary, tokenize


@dataclass
class Mention:
    """One place in a message. With several candidates, it does not say which one is meant."""

    written: str
    candidates: list[CompanyEntry]
    # Only the beginning of a name, such as "Mercedes" for "Mercedes-Benz Group AG".
    short: bool = False


@dataclass
class Found:
    mentions: list[Mention] = field(default_factory=list)
    similar: list[CompanyEntry] = field(default_factory=list)  # To ask "Did you mean ...?"
    ordinary: list[str] = field(default_factory=list)  # Tickers that are ordinary words.


@dataclass(frozen=True)
class Name:
    words: tuple[str, ...]
    core: int  # So many of them are needed. The rest is an ending such as "SE".


@lru_cache(maxsize=20_000)
def read_name(name: str) -> Name:
    words = [LEGAL.get(token.word, token.word) for token in tokenize(name) if token.word]
    if words[:1] == ["the"]:
        words = words[1:]
    core = len(words)
    while core and (words[core - 1] in LEGAL.values() or words[core - 1] == "and"):
        core -= 1
    return Name(tuple(words), core or len(words))


def find_companies(tokens: Sequence[Token], companies: Sequence[CompanyEntry]) -> Found:
    """Marks the tokens that belong to a company as used."""
    by_word: dict[str, list[tuple[CompanyEntry, Name]]] = defaultdict(list)
    by_ticker: dict[str, list[CompanyEntry]] = defaultdict(list)
    for company in companies:
        name = read_name(company.name)
        if name.words:
            by_word[name.words[0]].append((company, name))
        by_ticker[company.ticker].append(company)

    found = Found()
    for short in (False, True):
        if short and found.mentions:
            break
        at = 0
        while at < len(tokens):
            length, candidates = _match(tokens, at, by_word, by_ticker, short)
            if candidates:
                end = _with_ending(tokens, at + length)
                candidates = _in_country(tokens, candidates)
                written = " ".join(token.raw for token in tokens[at:end])
                found.mentions.append(Mention(written, candidates, short))
                for token in tokens[at:end]:
                    token.used = True
            at += length or 1

    if not found.mentions:
        for token in tokens:
            known = by_ticker.get(token.ticker or "", [])
            if known and token.word not in ("a", "i"):
                found.ordinary.append(token.ticker or "")
    unknown = {token.word for token in tokens if not token.used and not is_ordinary(token.word)}
    for company in companies:
        name = read_name(company.name)
        if unknown & {company.ticker.lower(), *name.words[: name.core]}:
            found.similar.append(company)
    return found


def _match(
    tokens: Sequence[Token],
    at: int,
    by_word: dict[str, list[tuple[CompanyEntry, Name]]],
    by_ticker: dict[str, list[CompanyEntry]],
    short: bool,
) -> tuple[int, list[CompanyEntry]]:
    """The companies that share the most words with the message from here on."""
    token = tokens[at]
    if token.used:
        return 0, []
    longest = 0
    best: list[CompanyEntry] = []
    if not token.marked:
        for company, name in (*by_word[token.word], *by_word[token.owner]):
            length = 0
            for word, following in zip(name.words, tokens[at:], strict=False):
                if word not in (LEGAL.get(following.word, following.word), following.owner):
                    break
                length += 1
            # "On", "News" and the like only name a company together with its ending.
            ordinary = all(is_ordinary(word) for word in name.words[: name.core])
            needed = 1 if short else name.core + ordinary
            if length < needed or (short and is_ordinary(token.word)):
                continue
            if length > longest:
                longest, best = length, []
            if length == longest and company not in best:
                best.append(company)
    if token.ticker and (token.marked or not is_ordinary(token.word)):
        listed = by_ticker.get(token.ticker, [])
        if listed and token.ticker_tokens > longest:
            longest, best = token.ticker_tokens, []
        if token.ticker_tokens == longest:
            best += [company for company in listed if company not in best]
    return longest, best


def _with_ending(tokens: Sequence[Token], end: int) -> int:
    """Past an ending that the company is not registered with, as in 'BMW AG'."""
    while end < len(tokens) and tokens[end].word in LEGAL and tokens[end - 1].end != ".":
        end += 1
    return end


def _in_country(tokens: Sequence[Token], candidates: list[CompanyEntry]) -> list[CompanyEntry]:
    """'SAP US' or 'the German one' decides between companies that are written alike."""
    for token in tokens:
        country = None
        if token.word in GERMAN or token.raw == "DE":
            country = "DE"
        elif token.word in AMERICAN:
            country = "US"
        if there := [company for company in candidates if company.country == country]:
            token.used = True
            return there
    return candidates
