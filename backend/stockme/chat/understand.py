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
from stockme.chat.phrases import quote
from stockme.chat.words import LETTER_OF, NUMBERS, ROLE_OF, Token
from stockme.models import Role

MOST_SYMBOLS = 80  # Nobody says that much about a lineup, and matching it would take time.
HUGE = 1_000_000_000  # Larger numbers are read as this one.
LONGEST_PHRASE = max(map(len, LETTER_OF))


ALL_BUT = (
    'I am not sure whom "but" leaves out here. Please name each role or number, such as '
    '"no bear", "judges on fake:one, the rest on fake:two" or '
    '"2 judges on fake:one and 3 judges on fake:two".'
)


class Refused(Exception):
    """The message changes nothing. The text says why."""


class UnknownWords(Refused):
    """There are words in it that nobody taught the chat. The text is empty, or what may help."""


class How(Enum):
    SET = "set"
    ADD = "add"
    REMOVE = "remove"
    PRESENT = "present"  # "With a bull": at least one.
    ALONE = "alone"  # "Only judges": nobody else.


Roles = tuple[Role, ...]  # Of one word: "bulls" names one, "analysts" names four.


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
ROLES = "[RS]"
SHAPES = {
    "company": "=?[yYD]?s?[tfn]?C[ky]*:?",
    "start": "!(?:[fn]?C[ky]*)?",
    "set": f"=?{ITEM}(?:&?{ITEM})*",
    "present": f"={ROLES}",
    # "Set the judges to 7", "judges: 7", "cut to 7 judges". With "to" it is never a step.
    "set to": f"[sud]?{ROLES}[t:]N|[+-]R[t:]N|[su+d-]?tNR",
    "step up": f"u{ROLES}bN",
    "step down": f"(?:d{ROLES}|-R)bN",
    "add": f"\\+(?:{ITEM}(?:&{ITEM})*|{ROLES})|=?\\+?(?:[NA]e|o)R(?:[n=]M)?|NRe",
    # "Add news back", "bring back the bear", "news back in".
    "back": f"[+s=]?{ROLES}r|[+s]r{ROLES}",
    "remove": "-(?:[NA]R(?:&[NA]R)*|[RS])|-?NlR|[NA]Rl|L(?:[NA]R|[RS])O",
    "without": f"=?[xX](?:{ROLES}|AR(?:[&|]AR)*)",
    "only": f"=?j{ROLES}|{ROLES}j",
    "nobody else": "z",
    "single": "=?g(?:[n=]M)?",
    "models": "[=s]?M[fn][RSvq]|[=s]?(?:w?f)?[RSvq](?:w?[n=t:]|w)M|[=s]?w?[nt:]?M",
}
STEPS = {"set to", "step up", "step down", "add", "back", "remove", "without"}
PATTERNS = {name: re.compile(shape) for name, shape in SHAPES.items()}
# Where one clause can end and the next begin. People leave out the "and" around a company,
# before "without", and behind it as in "no news 3 judges" and "no news with 3 judges".
CUTS = re.compile(
    "&|(?<=[Cky])(?=[^ky&:])|(?<=[Ck]:)(?=.)|(?<=[^&=])(?=[xX])|(?<=[RSMOegjlz])(?=[fn]C)"
    "|(?<=[^=j][RS])(?=[NA])|(?<=[xX][RS])(?==)"
)
# One model behind several numbers: "2 bulls and 2 bears on fake:a", with a comma as well.
SHARED_MODEL = re.compile(
    "[NAo]?[el]?[RS][el]?(?:,?&)?[NAo]?[el]?[RS][n=]M|(?<![xX])[NAo][el]?R[el]?,[NAo][el]?R[n=]M"
)
# What a number means behind one of these, only its writer knows. The verb is for the question.
STEP_VERBS = {
    **{"add": "add", "back": "add", "step up": "add"},
    **{"remove": "remove", "step down": "remove"},
}


def understand(tokens: Sequence[Token], mentions: Sequence[Mention], countries: set[int]) -> Wishes:
    found = _to_symbols(tokens, mentions, countries)
    all_but = re.search("v[^.E]*B", _letters(found)) is not None
    symbols = _join_lists(found)
    letters = _letters(symbols)
    # "No, make it 7 judges." and "Sorry, 3 judges."
    if opening := re.match("K,?(?:x[,;])?|x[,;]", letters):
        symbols, letters = symbols[opening.end() :], letters[opening.end() :]
    sentences = list(re.finditer("[^.E]+E?", letters))
    if any(re.match("&?(?:Q|D(?!C)|(?![PY]).*E$)", s[0]) for s in sentences):
        raise Refused(
            'I cannot answer questions, I only change the draft, such as with "use 7 judges".'
        )
    if any(symbol.letter == "?" for symbol in symbols):
        raise UnknownWords
    if len(symbols) > MOST_SYMBOLS:
        raise Refused("That is too much at once. Please say it in several messages.")
    if unclear := SHARED_MODEL.search(letters):
        words = _quote(tokens, symbols[unclear.start() : unclear.end()])
        raise Refused(f"For whom is the model in {words}?")
    reading = _Reading(tokens, all_but=all_but)
    for sentence in sentences:
        # "And a bear" goes on from the message before, so it can be one more or the only one.
        # "And DHL" could be a second company, so that is not read at all.
        begins_with_and = re.match("&(?![tfn]?C|[,;BE]|$)", sentence[0]) is not None
        reading.step = "add" if begins_with_and else None
        begin = sentence.start() + begins_with_and
        begin += letters.startswith("P", begin)
        # In "3 judges, and no news", the comma has said it already.
        for part in re.compile("(?:(?<=,)&)?([^,;BE]+)").finditer(letters, begin, sentence.end()):
            reading.behind_but = "B" in letters[sentence.start() : part.start()]
            reading.read_part(symbols[part.start(1) : part.end()])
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
    last = "[&|]" if letters[:at].endswith(("x", "X")) else "&"
    listed = re.compile(f"R(?:,R)*,?{last}R").match(letters, at)
    if not listed:
        return at + 1
    # In "no news, bull and bear on fake:a", the list of what is left out ends at the comma.
    goes_on = letters[listed.end() : listed.end() + 1] in tuple("n=t:wj")
    if goes_on and "," in listed[0] and letters[max(at - 1, 0)] in "xX-j":
        return at + 1
    return listed.end()


class _Reading:
    def __init__(self, tokens: Sequence[Token], *, all_but: bool) -> None:
        self.tokens = tokens
        self.all_but = all_but  # "All ... but ..." somewhere, to explain what is not understood.
        self.wishes = Wishes()
        self.step: str | None = None  # The verb of a step earlier in the sentence.
        self.behind_but = False
        self.shapes: set[str] = set()

    def read_part(self, part: list[Symbol]) -> None:
        """Cuts it into clauses. The longest shape wins."""
        letters = _letters(part)
        cuts = [cut.span() for cut in CUTS.finditer(letters) if cut.end() < len(letters)]
        cuts.append((len(letters), len(letters)))
        start = 0
        while start < len(letters):
            for end, following in reversed(cuts):
                if shape := _shape(letters[start:end]):
                    self._read_clause(shape, part[start:end])
                    start = following
                    break
            else:
                raise Refused(self._explain(part, letters))

    def _read_clause(self, shape: str, clause: list[Symbol]) -> None:
        letters = _letters(clause)
        named = [roles for symbol in clause for roles in symbol.named]
        number = next((symbol.number for symbol in clause if symbol.letter == "N"), None)
        models = next((symbol.models for symbol in clause if symbol.letter == "M"), ())
        wishes = self.wishes
        if shape == "set" and letters[0] != "=":
            self._check_bare(clause, letters)
        self.shapes.add(shape)
        self.step = STEP_VERBS.get(shape, self.step)
        if "X" in letters:
            self.step = "remove"
        elif shape == "without" and "A" in letters and not self.step:
            self.step = "leave out"

        if shape in ("set", "add", "remove") and re.search("[NAo]", letters):
            for item in re.finditer("([NAo])[el]?R(?:[n=](M))?", letters):
                count, last = clause[item.start()], clause[item.end() - 1]
                roles = clause[item.end() - (3 if item[2] else 1)].named[0]
                article = item[1] in "Ao"
                given = None if article else count.number
                wishes.changes.append(Change(roles, How(shape), given, last.models, article))
        elif shape in ("add", "remove"):  # "Add the bear".
            wishes.changes += [Change(roles, How(shape)) for roles in named]
        elif shape in ("present", "back", "only"):
            how = How.ALONE if shape == "only" else How.PRESENT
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

    def _check_bare(self, clause: list[Symbol], letters: str) -> None:
        """A number without a verb of its own. Raises Refused where it can mean two things."""
        words = self._words(clause)
        if self.behind_but and "models" in self.shapes:  # "All on fake:a but 2 judges".
            raise Refused(ALL_BUT)
        if self.step == "leave out" and "A" not in letters:
            return  # "Without a bull, 2 bears" is clear, "without a bull, a bear" is not.
        if self.step:
            # Agents are removed without naming a model, "remove 2 bears on fake:b" is no shape.
            model = re.search("[n=]M", letters) if self.step == "remove" else None
            change = self._words(clause[: model.start()]) if model else words
            raise Refused(
                f"Is {quote(words)} what you want in the end, or a change? Write "
                f"{quote(f'use {words}')} or {quote(f'{self.step} {change}')}."
            )

    def _explain(self, part: list[Symbol], letters: str) -> str:
        """Why a part is refused, and how to say it, if it is one of the usual ways to put it."""
        words = self._words(part)
        if self.all_but:
            return ALL_BUT
        if "Z" in letters:
            return (
                f"I am not sure what to do about {quote(words)}, as I only follow what should "
                'change. To leave a role out, write "no bear". What you do not name stays.'
            )
        if only := re.search("j([NA]R)(?![elnt=:])|(?<![=n])([NA]R)j", letters):
            at = only.start(only.lastindex or 0)
            number = self._words(part[at : at + 2])
            return (
                f"I am not sure about {quote(words)}. Write {quote(number)} if the others stay, or "
                f"{quote(f'{number} and nobody else')} if not."
            )
        if re.fullmatch("[RS]", letters):
            return (
                f"I am not sure what to do about {quote(words)}. Write {quote(f'with {words}')} or "
                f'{quote(f"no {words}")}, and in a list put "and" before the last.'
            )
        if re.search("[RS]A?[RS]", letters):
            return f'I am not sure how to read {quote(words)}. Please put "and" between the roles.'
        return f"I did not understand {quote(words)}."

    def _words(self, symbols: Sequence[Symbol]) -> str:
        return _text(self.tokens, symbols)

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
    return quote(_text(tokens, symbols))


def _text(tokens: Sequence[Token], symbols: Sequence[Symbol]) -> str:
    words = " ".join(token.raw for token in tokens[symbols[0].start : symbols[-1].end])
    return words.replace(" ,", ",")
