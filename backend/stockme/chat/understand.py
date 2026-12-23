"""Reads what a message asks for: numbers of agents, roles to leave out, and models.

It goes through the words once, from left to right. Whatever it has no use for stays
unused, so that the reply can say what was not understood.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from enum import Enum

from stockme.chat.words import (
    ADDS,
    ALL,
    FEWER,
    FILLER,
    JOINS,
    LEAVES_OUT,
    MORE,
    MULTIPLES,
    NEGATIONS,
    REMOVES,
    REST,
    ROLES,
    SMALL_NUMBERS,
    STARTS,
    VERBS,
    Token,
    word_set,
)
from stockme.forecasting.pipeline import ANALYSTS
from stockme.models import Role


class How(Enum):
    SET = "set"
    ADD = "add"
    REMOVE = "remove"
    PRESENT = "present"  # Named without a number, as in "with a bull and news".


@dataclass(frozen=True)
class Change:
    roles: tuple[Role, ...]  # One role, or all analysts at once.
    how: How
    number: int = 0


class Target(Enum):
    ALL = "all"
    REST = "rest"


Whom = tuple[Role, ...] | Target


@dataclass(frozen=True)
class ModelChoice:
    models: tuple[str, ...]  # To be used in turn.
    whom: Whom
    # Only for those that this message adds, as in "add 2 judges on fake:steady".
    joining: bool = False


@dataclass
class Wishes:
    changes: list[Change] = field(default_factory=list)
    single_agent: bool = False
    nobody_else: bool = False
    models: list[ModelChoice] = field(default_factory=list)
    wants_start: bool = False


MOST = 1_000_000_000  # Larger numbers are read as this one. Nobody can have that many agents.
NOUNS = word_set("agent agents analyst analysts researcher researchers case side")
AGENTS = word_set("agent agents")
ARTICLES = word_set("a an")
SEVERAL = word_set("judges bulls bears analysts agents researchers")
DETERMINERS = word_set("the of my our these those any all both")
KINDS = word_set("different separate independent individual")
BEFORE_A_ROLE = MORE | FEWER | ARTICLES | DETERMINERS | KINDS
LONGEST_PHRASE = 10  # Words. Looking further would only cost time.
NUMBER_WORDS = SMALL_NUMBERS.keys() | MULTIPLES.keys()
RAISES = word_set("raise increase")
LOWERS = word_set("reduce decrease lower")
TO_A_NUMBER = word_set("to be at is are should by")
WANTS = word_set("use include want need have take")
# What can stand between a role and its model, as in "the judges should run on ...".
LINKS = VERBS | word_set("on using uses via to are is be by from at the")
NO_MEANING = FILLER | JOINS | ALL | VERBS | word_set("plus but out only")
NOBODY_ELSE = (("nobody", "else"), ("noone", "else"), ("no", "one", "else"), ("nothing", "else"))


def understand(tokens: Sequence[Token], *, follow_up: bool) -> Wishes:
    return _Reading(tokens, follow_up).read()


@dataclass
class _Phrase:
    """Such as '2 more judges'."""

    start: int
    end: int
    roles: tuple[Role, ...]
    number: int | None = None
    article: bool = False
    step: How | None = None  # Set by "more", "another" or "fewer".


class _Reading:
    def __init__(self, tokens: Sequence[Token], follow_up: bool) -> None:
        self.tokens = tokens
        self.follow_up = follow_up
        self.wishes = Wishes()
        # Which token names which roles, to find out whom a model is for.
        self.named: dict[int, tuple[Role, ...]] = {}

    def read(self) -> Wishes:
        # What a number of agents means at this point of the sentence. "Without" differs
        # from "remove": without a bull there is none, while removing a bull takes one.
        mode, without = How.SET, False
        at = 0
        while at < len(self.tokens):
            token, word, start = self.tokens[at], self.tokens[at].word, at
            at += 1
            if token.used or token.model:
                pass
            elif end := self._nobody_else(start):
                self.wishes.nobody_else, at = True, end
            elif word in NEGATIONS:
                at, without = self._negation(start)
                mode = How.REMOVE if without else How.SET
            elif word == "no" and token.end:
                token.used = True  # As in "No, make it 7 judges".
            elif word in LEAVES_OUT or self._is_leave_out(start):
                mode, without, token.used = How.REMOVE, True, True
            elif word in REMOVES:
                mode, without, token.used = How.REMOVE, False, True
            elif word in ADDS or (word == "plus" and self.follow_up):
                mode, without, token.used = How.ADD, False, True
            elif end := self._single_agent(start):
                self.wishes.single_agent, at = True, end
            elif phrase := self._phrase(start):
                at = phrase.end
                if without and phrase.number is not None:
                    # "Without news and 7 judges": the number begins something new.
                    mode, without = How.SET, False
                self._change(phrase, mode, without)
            elif word in STARTS:
                self.wishes.wants_start = token.used = True
            elif word in NO_MEANING:
                token.used = True
                if word in VERBS or word in ("plus", "but"):
                    mode, without = How.SET, False
            if self.tokens[at - 1].end == ".":
                mode, without = How.SET, False
        self._choose_models()
        return self.wishes

    # Agents

    def _phrase(self, start: int) -> _Phrase | None:
        phrase = _Phrase(start, start, ())
        at = start
        while not phrase.roles:
            if at > start and (not self._follows(at) or at > start + LONGEST_PHRASE):
                return None
            token = self.tokens[at]
            if roles := _roles(token):
                phrase.roles = self.named[at] = roles
                at += 1
            elif read := self._number(at):
                if phrase.number is not None:
                    return None
                phrase.number, at = read
            elif token.word in BEFORE_A_ROLE or token.model:
                if token.word in MORE | FEWER:
                    phrase.step = How.ADD if token.word in MORE else How.REMOVE
                phrase.article |= token.word in ARTICLES or token.word == "another"
                at += 1
            else:
                return None
        if self._follows(at, NOUNS):
            at += 1
        counted = phrase.number is not None or phrase.article
        if counted and self._follows(at, MORE | FEWER):  # "One judge fewer".
            phrase.step = How.ADD if self.tokens[at].word in MORE else How.REMOVE
            at += 1
        phrase.end = at
        if not counted:
            self._number_behind(phrase)
        return phrase

    def _number_behind(self, phrase: _Phrase) -> None:
        """'Set the judges to 7', 'judges: 7' or 'raise the judges by 2'."""
        at = phrase.end
        while self._follows(at, TO_A_NUMBER):
            at += 1
        read = self._number(at) if self._follows(at) else None
        if read is None:
            return
        behind = read[1]
        while self._follows(behind, BEFORE_A_ROLE):
            behind += 1
        if self._follows(behind) and _roles(self.tokens[behind]):
            return  # In "judges, bull and 2 bears", the 2 is about the bears.
        before = self.tokens[max(0, phrase.start - 3) : phrase.start]
        verb = next((token for token in before if token.word in RAISES | LOWERS), None)
        if self.tokens[at - 1].word == "by":
            if verb is None:
                return
            phrase.step = How.ADD if verb.word in RAISES else How.REMOVE
        if verb is not None:
            verb.used = True
        phrase.number, phrase.end = read

    def _change(self, phrase: _Phrase, mode: How, without: bool) -> None:
        how, number = phrase.step or mode, phrase.number
        several = self.tokens[phrase.end - 1].word in SEVERAL
        if number is None and not without and (phrase.article or (how is How.ADD and not several)):
            number = 1
        if number is None and (how is How.ADD or phrase.step):
            return  # "More judges" does not say how many, so it is not understood.
        for token in self.tokens[phrase.start : phrase.end]:
            token.used = token.used or not token.model
        if number is None:
            change = Change(phrase.roles, How.SET if how is How.REMOVE else How.PRESENT)
        else:
            change = Change(phrase.roles, how, number)
        self.wishes.changes.append(change)

    def _number(self, at: int) -> tuple[int, int] | None:
        """A whole number in digits or words, and where it ends."""
        raw = self.tokens[at].raw.replace(",", "")
        if raw.isdecimal():
            return (int(raw) if len(raw) < 10 else MOST), at + 1
        if self.tokens[at].word in ARTICLES and self._follows(at + 1, NUMBER_WORDS):
            at += 1  # "A hundred".
        total, part, start = 0, 0, at
        while at == start or self._follows(at):
            word = self.tokens[at].word
            if word in MULTIPLES:
                part = max(part, 1) * MULTIPLES[word]
                if part >= 1000:
                    total, part = total + part, 0
            elif word in SMALL_NUMBERS and (
                part % 100 == 0 or (part % 10 == 0 and part % 100 > 10)
            ):
                part += SMALL_NUMBERS[word]
            else:
                break
            at += 1
        return None if at == start else (min(total + part, MOST), at)

    def _single_agent(self, start: int) -> int | None:
        """'A single agent' is the control: one judge that reads everything itself."""
        read = self._number(start)
        if read is None or read[0] != 1 or not self._follows(read[1], AGENTS):
            return None
        self.named[read[1]] = (Role.JUDGE,)
        return self._use(start, read[1] + 1)

    def _nobody_else(self, start: int) -> int | None:
        """'5 judges and nobody else', 'only judges' or 'judges only'. But not 'only 5 judges'."""
        for words in NOBODY_ELSE:
            if tuple(token.word for token in self.tokens[start : start + len(words)]) == words:
                return self._use(start, start + len(words))
        if self.tokens[start].word != "only":
            return None
        at = start + 1
        while self._follows(at, {"the"}):
            at += 1
        if self._follows(at):
            return self._use(start, at) if _roles(self.tokens[at]) else None
        return self._use(start, at) if start - 1 in self.named else None

    def _negation(self, start: int) -> tuple[int, bool]:
        """'Don't use news' leaves news out. Any other 'not' is too easy to get wrong."""
        at = start + 1
        while self._follows(at, WANTS | DETERMINERS | ARTICLES):
            at += 1
        if self._follows(at) and _roles(self.tokens[at]):
            return self._use(start, at), True
        at = start + 1
        while self._follows(at) and self.tokens[at].word != "but":
            at += 1
        return at, False

    def _is_leave_out(self, start: int) -> bool:
        """'Leave the bear out' and 'take out the bear', but not 'take 5 judges'."""
        if self.tokens[start].word not in ("leave", "take"):
            return False
        at = start + 1
        while self._follows(at) and self.tokens[at].word != "out":
            at += 1
        return self._follows(at)

    # Models

    def _choose_models(self) -> None:
        at = 0
        while at < len(self.tokens):
            start, models = at, []
            while at < len(self.tokens) and self.tokens[at].model:
                models.append(self.tokens[at].raw)
                self.tokens[at].used = True
                at += 1
                if self._word(at) in JOINS and at + 1 < len(self.tokens):
                    at += self.tokens[at + 1].model  # "fake:a, fake:b and fake:c"
            if models:
                whom = self._whom_behind(at) or self._whom_before(start) or Target.ALL
                last = {role: c.how for c in self.wishes.changes for role in c.roles}
                joining = isinstance(whom, tuple) and all(last.get(r) is How.ADD for r in whom)
                self.wishes.models.append(ModelChoice(tuple(models), whom, joining))
            else:
                at += 1

    def _whom_behind(self, at: int) -> Whom | None:
        """'... for the judges and the bear', or 'fake:a judges'."""
        if self.tokens[at - 1].end:
            return None
        if self._word(at) not in ("for", "as"):
            return self.named.get(at)
        at += 1
        everyone = False
        while self._word(at) in DETERMINERS | ARTICLES | ALL | AGENTS or self._is_number(at):
            everyone = everyone or self._word(at) in ALL
            at += 1
        if self._word(at) in REST:
            self.tokens[at].used = True
            return Target.REST
        roles: list[Role] = []
        while at in self.named:
            roles += self.named[at]
            at += 2 if self._word(at + 1) in NOUNS else 1
            joined = self._word(at) in JOINS or self.tokens[at - 1].end == ","
            while self._word(at) in JOINS | {"the"}:
                at += 1
            own_model = at + 2 < len(self.tokens) and self.tokens[at + 2].model
            if not joined or (self._word(at + 1) in LINKS and own_model):
                break  # "For the judges, bull on fake:b": the bull has its own model.
        return tuple(roles) or (Target.ALL if everyone else None)

    def _whom_before(self, start: int) -> Whom | None:
        """'The judges on ...', 'bull and bear with ...' or 'everyone on ...'."""
        at = start - 1
        while at >= 0 and self.tokens[at].word in LINKS and not self.tokens[at].end:
            at -= 1
        if at < 0 or self.tokens[at].end:
            return None
        if at not in self.named and self.tokens[at].word in NOUNS:
            at -= at - 1 in self.named
        if self._word(at) in REST:
            self.tokens[at].used = True
            return Target.REST
        roles: list[Role] = []
        joined = False
        while at in self.named:
            roles += self.named[at]
            at -= 1
            while self._word(at) == "the":
                at -= 1
            if self._word(at) in JOINS:
                at, joined = at - 1, True
            elif not (joined and at >= 0 and self.tokens[at].end == ","):
                break  # Only "filings, news and numbers on ..." is one list, with its "and".
        everyone = self._word(at) in ALL or (
            self._word(at) in AGENTS and self._word(at - 1) in ALL | DETERMINERS
        )
        return tuple(roles) or (Target.ALL if everyone else None)

    # Tokens

    def _word(self, at: int) -> str:
        return self.tokens[at].word if 0 <= at < len(self.tokens) else ""

    def _is_number(self, at: int) -> bool:
        return at < len(self.tokens) and self._number(at) is not None

    def _follows(self, at: int, words: Collection[str] | None = None) -> bool:
        """Whether this token goes on with the same part of the sentence."""
        if at >= len(self.tokens) or self.tokens[at].used or self.tokens[at - 1].end:
            return False
        return words is None or self.tokens[at].word in words

    def _use(self, start: int, end: int) -> int:
        for token in self.tokens[start:end]:
            token.used = True
        return end


def _roles(token: Token) -> tuple[Role, ...] | None:
    if token.word in ROLES:
        return (Role(ROLES[token.word]),)
    return ANALYSTS if token.word in ("analyst", "analysts") else None
