"""Reads a message, all or nothing: either every clause has one of the shapes below, or the
message is refused and changes nothing. Guessing at half a sentence would turn "all but the
judges" into its opposite.

Each word or phrase becomes one letter (see PHRASES in words.py). These have more to them:
C a company, R one role, S several roles, N a number, M one or more models, ? unknown.
A message is cut into clauses, and the letters of a clause have to match a shape in full.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum

from stockme.chat.companies import Mention
from stockme.chat.phrases import quote, some
from stockme.chat.words import LETTER_OF, NUMBERS, ROLE_OF, Token
from stockme.models import Role

MOST_SYMBOLS = 80  # Nobody says that much about a lineup, and matching it would take time.
HUGE = 1_000_000_000  # Larger numbers are read as this one.
LONGEST_PHRASE = max(map(len, LETTER_OF))


class Refused(Exception):
    """The message changes nothing. The text says why."""


class UnknownWords(Refused):
    pass


class How(Enum):
    SET = "set"
    ADD = "add"
    REMOVE = "remove"
    PRESENT = "present"  # "With a bull": at least one.
    ALONE = "alone"  # "Only judges": nobody else.


Roles = tuple[Role, ...]  # Of one word: "bulls" names one, "analysts" names three.


@dataclass(frozen=True)
class Change:
    roles: Roles
    how: How
    number: int | None = None  # None is "a bull", "the bull" or "bulls".
    models: tuple[str, ...] = ()
    article: bool = False


@dataclass
class Wishes:
    changes: list[Change] = field(default_factory=list)
    nobody_else: bool = False
    single_agent: bool = False
    # For these roles, for "all", or for the "rest" that the message gives no model.
    models: list[tuple[Roles | str, tuple[str, ...]]] = field(default_factory=list)
    wants_start: bool = False


@dataclass
class Symbol:
    letter: str
    start: int
    end: int  # Of its tokens.
    number: int = 0
    named: tuple[Roles, ...] = ()
    models: tuple[str, ...] = ()


ITEM = "[NA]R(?:[n=]M)?"  # "2 judges", "2 judges on fake:a".
ITEMS = f"{ITEM}(?:&?{ITEM})*"
ROLES = "[RS]"
SHAPES = {
    "company": "[yY=]?s?[tfn]?Ck*:?",
    "start": "!(?:[fn]?Ck*)?",
    "set": f"=?{ITEMS}",
    "present": f"={ROLES}",
    # "Set the judges to 7", "judges: 7", "cut to 7 judges". With "to" it is never a step.
    "set to": f"[sud]?{ROLES}[t:]N|[+-]R[t:]N|[su+d-]?tNR",
    "step up": f"u{ROLES}bN",
    "step down": f"(?:d{ROLES}|-R)bN",
    "add": f"\\+(?:{ITEMS}|{ROLES})|=?\\+?(?:[NA]eR|oR)|NRe",
    "remove": "-(?:[NA]R(?:&?[NA]R)*|[RS])|-?NlR|[NA]Rl|L(?:[NA]R|[RS])O",
    "without": f"=?x(?:{ROLES}|AR(?:[&|]AR)*)",
    "only": f"=?j{ROLES}|{ROLES}j",
    "nobody else": "z",
    "single": "=?g(?:[n=]M)?",
    "models": "[=s]?M[fn][RSvq]|[=s]?(?:w?f)?[RSvq](?:w?[n=t:]|w)M|[=s]?w?[nt:]?M",
}
STEPS = {"set to", "step up", "step down", "add", "remove", "without"}
PATTERNS = {name: re.compile(shape) for name, shape in SHAPES.items()}
# Where one clause can end and the next begin. People leave out the "and" around a company
# and before "without".
CUTS = re.compile("&|(?<=[Ck])(?=[^k&:])|(?<=[Ck]:)(?=.)|(?<=[^&=])(?=x)|(?<=[RSMOegjlz])(?=[fn]C)")


def understand(tokens: Sequence[Token], mentions: Sequence[Mention], countries: set[int]) -> Wishes:
    symbols = _join_lists(_to_symbols(tokens, mentions, countries))
    letters = _letters(symbols)
    if re.match("x[,;]", letters):  # "No, make it 7 judges."
        symbols, letters = symbols[2:], letters[2:]
    sentences = list(re.finditer("[^.E]+E?", letters))
    if any(s[0][0] == "Q" or (s[0][-1] == "E" and s[0][0] not in "PY") for s in sentences):
        raise Refused("I cannot answer questions, I only change the draft.")
    if unknown := [_quote(tokens, [symbol]) for symbol in symbols if symbol.letter == "?"]:
        raise UnknownWords(f"I did not understand {some(unknown)}.")
    if len(symbols) > MOST_SYMBOLS:
        raise Refused("That is too much at once. Please say it in several messages.")
    reading = _Reading(tokens)
    for sentence in sentences:
        reading.steps = 0
        begin = sentence.start() + (sentence[0][0] == "P")
        for part in re.compile("[^,;E]+").finditer(letters, begin, sentence.end()):
            reading.read_part(symbols[part.start() : part.end()])
    return reading.finish()


def _letters(symbols: Sequence[Symbol]) -> str:
    return "".join(symbol.letter for symbol in symbols)


def _to_symbols(
    tokens: Sequence[Token], mentions: Sequence[Mention], countries: set[int]
) -> list[Symbol]:
    companies = {mention.start: mention.end for mention in mentions}
    symbols: list[Symbol] = []
    at = 0
    while at < len(tokens):
        token = tokens[at]
        digits = token.raw.replace(",", "")
        symbol = Symbol("?", at, at + 1)
        if at in companies:
            symbol = Symbol("C", at, companies[at])
        elif at in countries:
            symbol.letter = ""
        elif token.raw in (",", ";", ".", ":", "?"):
            symbol.letter = "E" if token.raw == "?" else token.raw
        elif token.is_model:
            symbol.letter, symbol.models = "M", (token.raw,)
        elif digits.isdecimal():
            symbol.letter, symbol.number = "N", int(digits) if len(digits) < 10 else HUGE
        elif token.word:
            symbol = _read_words(tokens, at) or symbol
        if symbol.letter:
            symbols.append(symbol)
        at = symbol.end
    return symbols


def _read_words(tokens: Sequence[Token], at: int) -> Symbol | None:
    """The longest phrase from here on."""
    words = tuple(token.word for token in tokens[at : at + LONGEST_PHRASE])
    for length in range(len(words), 0, -1):
        phrase, end = words[:length], at + length
        if phrase in LETTER_OF:
            return Symbol(LETTER_OF[phrase], at, end)
        if phrase in ROLE_OF:
            return Symbol("R", at, end, named=(tuple(map(Role, ROLE_OF[phrase].split())),))
    return Symbol("N", at, at + 1, NUMBERS[words[0]]) if words[0] in NUMBERS else None


def _join_lists(symbols: list[Symbol]) -> list[Symbol]:
    """Makes one symbol of "filings, news and numbers" and of "fake:a, fake:b"."""
    letters = _letters(symbols)
    joined: list[Symbol] = []
    at = 0
    while at < len(symbols):
        first, end = symbols[at], at + 1
        if letters[at : at + 2] in ("vR", "AN"):  # "All judges" are the judges, and "a dozen" 12.
            at += 1
            continue
        if first.letter == "M" and (found := re.compile("(?:,?&?M)+").match(letters, end)):
            end = found.end()
        elif first.letter == "R" and (end := _end_of_roles(letters, at)) > at + 1:
            first.letter = "S"
        first.named = tuple(roles for symbol in symbols[at:end] for roles in symbol.named)
        first.models = tuple(model for symbol in symbols[at:end] for model in symbol.models)
        first.end = symbols[end - 1].end
        joined.append(first)
        at = end
    return joined


def _end_of_roles(letters: str, at: int) -> int:
    # "Or" only makes a list behind "no". Elsewhere it leaves a choice open.
    last = "[&|]" if letters[:at].endswith("x") else "&"
    listed = re.compile(f"R(?:,R)*,?{last}R").match(letters, at)
    if not listed:
        return at + 1
    # In "no news, bull and bear on fake:a", the list of what is left out ends at the comma.
    goes_on = letters[listed.end() : listed.end() + 1] in tuple("n=t:wj")
    if goes_on and "," in listed[0] and letters[max(at - 1, 0)] in "x-j":
        return at + 1
    return listed.end()


class _Reading:
    def __init__(self, tokens: Sequence[Token]) -> None:
        self.tokens = tokens
        self.wishes = Wishes()
        # Behind "add 2 bulls", it is not clear whether "3 judges" are to be added as well.
        # Only behind "add a bull" or "drop the bear", one single number after a comma starts
        # something new. This is 1 behind such a step, and 2 where no number may follow.
        self.steps = 0
        self.shapes: set[str] = set()

    def read_part(self, part: list[Symbol]) -> None:
        """Cuts it into clauses. The longest shape wins."""
        letters = _letters(part)
        if re.search("[RS]&?[NA]?[RS][n=]M", letters):  # "2 bulls and 2 bears on fake:a".
            raise Refused(f"For whom is the model in {_quote(self.tokens, part)}?")
        cuts = [cut.span() for cut in CUTS.finditer(letters) if cut.end() < len(letters)]
        cuts.append((len(letters), len(letters)))
        start = 0
        while start < len(letters):
            for end, following in reversed(cuts):
                if shape := _shape(letters[start:end]):
                    self._read_clause(shape, part[start:end], joined=start > 0)
                    start = following
                    break
            else:
                raise Refused(f"I did not understand {_quote(self.tokens, part)}.")

    def _read_clause(self, shape: str, clause: list[Symbol], *, joined: bool) -> None:
        letters = _letters(clause)
        named = [roles for symbol in clause for roles in symbol.named]
        number = next((symbol.number for symbol in clause if symbol.letter == "N"), None)
        models = next((symbol.models for symbol in clause if symbol.letter == "M"), ())
        wishes = self.wishes
        self.shapes.add(shape)

        if shape != "set" or letters[0] == "=":
            self.steps = (1 + ("N" in letters)) if shape in ("add", "remove") else 0
        elif self.steps:
            self.steps += 1
            if self.steps > 2 or letters != "NR" or number == 1 or joined:
                raise Refused(
                    f"I am not sure about {_quote(self.tokens, clause)}: is that the number you "
                    "want, or a change to it? Please say it in a message of its own."
                )

        if shape in ("set", "add", "remove") and re.search("[NA]", letters):
            for item in re.finditer("([NA])[el]?R(?:[n=](M))?", letters):
                count, last = clause[item.start()], clause[item.end() - 1]
                roles = clause[item.end() - (3 if item[2] else 1)].named[0]
                article = item[1] == "A"
                given = None if article else count.number
                wishes.changes.append(Change(roles, How(shape), given, last.models, article))
        elif shape in ("add", "remove"):  # "Another judge" and "add the bear".
            wishes.changes += [Change(r, How(shape), article="o" in letters) for r in named]
        elif shape in ("present", "only"):
            how = How.PRESENT if shape == "present" else How.ALONE
            wishes.changes += [Change(roles, how) for roles in named]
        elif shape in ("set to", "step up", "step down", "without"):
            how = {"step up": How.ADD, "step down": How.REMOVE}.get(shape, How.SET)
            wishes.changes += [Change(roles, how, number or 0) for roles in named]
        elif shape == "single":
            wishes.changes.append(Change((Role.JUDGE,), How.SET, 1))
            wishes.nobody_else = wishes.single_agent = True
            if models:
                wishes.models.append(((Role.JUDGE,), models))
        elif shape == "models":
            whom = "all" if "v" in letters else "rest" if "q" in letters else "unnamed"
            wishes.models.append((tuple(r for roles in named for r in roles) or whom, models))
        elif shape == "nobody else":
            wishes.nobody_else = True
        elif shape == "start":
            wishes.wants_start = True

    def finish(self) -> Wishes:
        wishes = self.wishes
        targets = [target for target, _ in wishes.models]
        names_roles = bool(wishes.changes) or any(isinstance(target, tuple) for target in targets)
        if "unnamed" in targets and (names_roles or len(targets) > 1):
            raise Refused('For whom is the model? Write "for the judges" or "for everyone".')
        if "rest" in targets and not names_roles:
            raise Refused("The rest of whom? Please name the roles.")
        if wishes.single_agent and len(wishes.changes) > 1:
            raise Refused("A single agent works alone, so there is no place for others.")
        # Behind "add a judge", "nothing else" means no other change.
        whole = wishes.changes and not self.shapes & STEPS
        if "nobody else" in self.shapes and not whole:
            raise Refused("Nobody else than whom? Please list all roles that you want.")
        return wishes


def _shape(letters: str) -> str | None:
    return next((name for name, shape in PATTERNS.items() if shape.fullmatch(letters)), None)


def _quote(tokens: Sequence[Token], symbols: Sequence[Symbol]) -> str:
    return quote(" ".join(token.raw for token in tokens[symbols[0].start : symbols[-1].end]))
