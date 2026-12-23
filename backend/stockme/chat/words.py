"""Cuts a message into words, and knows which words are ordinary."""

import re
import unicodedata
from dataclasses import dataclass

# A number like 1,000 stays in one piece. Otherwise commas separate.
PIECE = re.compile(r"\d{1,3}(?:,\d{3})+(?![\w,])|[^\s,;]+|[,;]")
JOINT = re.compile(r"[-/=+\u2010-\u2015]|\.(?=com$)", re.IGNORECASE)
OPENING, CLOSING = "\"'([{<*_`“\u2018„«", "\"')]}>*_`”\u2019“».!?:…"
DASHES = ("-", "--", "\u2013", "\u2014")
LETTERS = str.maketrans({"ø": "o", "ł": "l", "æ": "a", "œ": "o", "đ": "d"})
UMLAUTS = re.compile("([aou])e")


@dataclass
class Token:
    raw: str
    word: str  # As plain() makes it, so that spellings can be compared.
    end: str = ""  # What follows: "" for nothing, "," or "." for the end of a sentence.
    model: bool = False  # Looks like provider:model.
    ticker: str | None = None  # Set if a ticker could start here,
    ticker_tokens: int = 1  # which can be cut in two, such as BRK-B.
    marked: bool = False  # Written as $ABC, so it can only be a ticker.
    used: bool = False

    @property
    def owner(self) -> str:
        """'Example' in "Example's"."""
        return self.word[:-1] if self.raw.lower().endswith(("'s", "\u2019s")) else self.word


def plain(word: str) -> str:
    """Without case, accents and dots. 'Münchener', 'Muenchener' and 'Munchener' become one."""
    parts = unicodedata.normalize("NFKD", word.casefold().translate(LETTERS))
    return UMLAUTS.sub(r"\1", "".join(letter for letter in parts if letter.isalnum()))


def tokenize(text: str) -> list[Token]:
    text = unicodedata.normalize("NFKC", text)
    tokens: list[Token] = []
    for found in PIECE.finditer(text):
        piece = found[0]
        bare = piece.lstrip(OPENING).rstrip(CLOSING)
        end = ""
        if piece in ",;":
            end = ","
        elif any(mark in ".!?" for mark in piece[len(piece.rstrip(CLOSING)) :]):
            end = "."
        if bare == "&" or any(letter.isalnum() for letter in bare):
            tokens += _cut(bare)
        elif bare in DASHES:
            end = ","
        # A sentence that has ended stays ended, whatever punctuation follows.
        if end and tokens and tokens[-1].end != ".":
            tokens[-1].end = end
    return tokens


def _cut(piece: str) -> list[Token]:
    """One piece between spaces is often one word, but 'bull/bear' and 'AT&T' are more."""
    before, colon, after = piece.partition(":")
    if colon and plain(before) not in ROLES:
        return [Token(piece, "", model=True)]
    if colon:
        return [*_cut(before), *_cut(after)]
    if piece[0] == "$" and any(letter.isalpha() for letter in piece):
        return [Token(piece, plain(piece), ticker=piece[1:].upper(), marked=True)]
    if piece[0] in "-+$":
        return [Token(piece, "")]  # Such as -3 or $5. Not a number of agents.
    parts = [part for part in JOINT.split(piece.replace("&", "-and-")) if part]
    # In capitals it is the country, while "us" is an ordinary word.
    tokens = [Token(part, "usa" if part == "US" else plain(part)) for part in parts]
    ticker = re.sub("['\u2019]s$", "", piece)
    if ticker.isupper():
        tokens[0].ticker, tokens[0].ticker_tokens = ticker, len(tokens)
    return tokens


def word_set(text: str) -> frozenset[str]:
    return frozenset(plain(word) for word in text.split())


ROLES = {
    "filing": "filings",
    "filings": "filings",
    "news": "news",
    "numbers": "numbers",
    "bull": "bull",
    "bulls": "bull",
    "bullish": "bull",
    "bear": "bear",
    "bears": "bear",
    "bearish": "bear",
    "judge": "judge",
    "judges": "judge",
}

# fmt: off
SMALL_NUMBERS = {
    "zero": 0, "one": 1, "single": 1, "two": 2, "couple": 2, "pair": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
# fmt: on
MULTIPLES = {"dozen": 12, "hundred": 100, "thousand": 1000, "million": 1_000_000}


# Words that say nothing the chat would have to act on. Every other word that it has
# no use for is named in the reply.
FILLER = word_set(
    """
    a about agent agents ahead ai also am an analyse analyses analysis analyst analysts analyze
    and any are as ask at be before being between both build by calculate can case check choose
    come coming company compose consider cost costs could create default did different do does
    draft each earnings eps estimate estimated every examine expected figure find for forecast
    forecasting forecasts from full get getting give go going good got great has have having
    hello help here hey hi how i in include including independent individual investigate is it
    its just keep know let lets like line lineup lineups look looking make making many may me
    model models much my need needs next nice now of ok okay on once or our out own panel people
    per perform plan please plz predict prediction predictions prepare price put quarter
    quarterly question really report reported reporting reports research researched researcher
    researchers researching result results role roles run running season see separate set setup
    shall share shares should show side so something stock stocks study such sure take taking
    team tell thank thanks that the their them then there these they thing this those to
    together too total try up upcoming us use used uses using very via want wants was way we
    well were what whats when which who will wish with work working would write yes yet you your
    """
)
STARTS = word_set("start starts begin launch execute save confirm")
VERBS = word_set(
    "make use set with want change have give keep take put need get for should let run"
)
ADDS = word_set("add adds adding")
REMOVES = word_set("remove removing drop delete minus cut")
LEAVES_OUT = word_set("no without skip exclude excluding omit rid")
NEGATIONS = word_set("not dont never doesnt wont")
MORE = word_set("more extra additional another further")
FEWER = word_set("fewer less")
JOINS = word_set("and or nor")
ALL = word_set("all every everyone everybody everything each")
REST = word_set("rest others other else remaining")
GERMAN, AMERICAN = word_set("german germany"), word_set("american america usa")

# Endings of company names. People leave them out, or write them in another way.
LEGAL = {
    **{word: word for word in word_set("se ag plc llc gmbh kgaa kg nv sa spa ab asa oyj com")},
    **dict.fromkeys(("corp", "corporation"), "corporation"),
    **dict.fromkeys(("inc", "incorporated"), "incorporated"),
    **dict.fromkeys(("co", "company", "companies"), "company"),
    **dict.fromkeys(("ltd", "limited"), "limited"),
    **dict.fromkeys(("group", "holding", "holdings", "aktiengesellschaft"), "group"),
}

# None of these is taken for a ticker or a company on its own, though many are one:
# A, ALL, IT, ON, NOW. With a dollar sign they are: $ALL.
ORDINARY = (
    FILLER
    | STARTS
    | VERBS
    | ADDS
    | REMOVES
    | LEAVES_OUT
    | NEGATIONS
    | MORE
    | FEWER
    | JOINS
    | ALL
    | REST
    | GERMAN
    | AMERICAN
    | ROLES.keys()
    | SMALL_NUMBERS.keys()
    | MULTIPLES.keys()
    | LEGAL.keys()
    | word_set(
        """
        after again api best big but ceo cheap cheaper cheapest day days de double down eur fast
        few free gap half he her high his if instead key last low man max min more most new
        nobody none noone nothing off old only open order out over plus real same several she
        small some spy than today tomorrow two usd week year years
        """
    )
)


def is_ordinary(word: str) -> bool:
    return word in ORDINARY or word.isdecimal() or not word
