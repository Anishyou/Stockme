"""What the agent that compares two reports is told, and which of its findings are kept.

Whatever a finding quotes is looked up here: each passage has to stand word for word in the right
report. PROMPT_VERSION and PRICE_PROMPT_VERSION cover this wording as well, so a change of it needs
a new version of both. See docs/specs/039-what-changed.md.
"""

import re
from collections.abc import Iterable, Sequence
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel

from stockme.forecasting.answers import Findings, Text, parse, storable
from stockme.forecasting.instructions import Instruction, told_to
from stockme.forecasting.plan import Change, Claim, Document, Passage
from stockme.forecasting.prompts import (
    MAX_OUTPUT_TOKENS,
    Material,
    json_object,
    one_line,
    system_text,
)
from stockme.models import ChangeKind, Direction, ReportMark, Role
from stockme.providers import Prompt

TASK = (
    "You compare two reports by the same company: the newest one and the one before it. Find what "
    "changed in what the company says about itself: an outlook or a target that became weaker or "
    "stronger, a promise or a plan that is no longer there, a new risk. That figures differ from "
    "one quarter to the next is no such change."
)
RULES = (
    "Give the changes that matter most for the company, at most ten, the most important first. "
    "'old' is the passage from the earlier report and 'new' the one from the newest report. Copy "
    "each word for word, one or two sentences, and never put words of your own there. If only one "
    "of the reports says something, also in other words, leave the other passage empty. 'text' "
    "says in one sentence what changed. 'kind' is 'outlook', 'promise', 'risk' or 'other'. "
    "'direction' says whether the change is 'better' or 'worse' for the company, or 'unclear'. An "
    "empty list is a valid answer."
)

SCHEMA = json_object(
    {
        "changes": {
            "type": "array",
            "items": json_object(
                {
                    "kind": {"type": "string", "enum": [str(kind) for kind in ChangeKind]},
                    "direction": {"type": "string", "enum": [str(way) for way in Direction]},
                    "text": {"type": "string"},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                }
            ),
        }
    }
)

FEWEST_WORDS = 3  # A shorter quote is found anywhere and proves nothing.
_INVISIBLE = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")
_DOUBLE_QUOTES = re.compile("[\u201c-\u201f\u00ab\u00bb\u2033\uff02]|''|,,")
_SINGLE_QUOTES = re.compile("[\u2018-\u201b\u2039\u203a\u02bc\u2032`\u00b4]")
_DASHES = re.compile(r" ?[-\u2010-\u2015\u2212]+ ?")

# What may not stand right before or after a quote, because it would cut a word or a number.
# "Non-recurring" is the opposite of "recurring".
_BETWEEN_WORDS = re.compile(r"(?!(?<=\w)\w)")
_BEFORE_WORD = re.compile(_BETWEEN_WORDS.pattern + r"(?<!(?i:\bnon-))")
_MONEY = "$\u20ac\u00a3"
_BEFORE_NUMBER = re.compile(
    r"(?<![\w.,'-])"  # Its first digits or its sign,
    r"(?<!\d (?=\d{3}(?!\d)))"  # "1 500",
    rf"(?<!(?i:\bminus ))(?<!-[{_MONEY}])"  # "minus 5" and "-$5",
    r"(?<!\d (?i:to) )(?<!\d% (?i:to) )(?<!\d (?i:bis) )(?<!\d% (?i:bis) )"  # "3 to 5",
    rf"(?<!\((?=[{_MONEY}]?[\d.,]+[^()\d]{{0,9}}\)))"  # or "(5)" for a loss.
)
# A minus that belongs to the quote, unless it is the middle of "3-5".
_BEFORE_MINUS = re.compile(r"(?<![\d%])")
# The end of a range, such as "3-5" or "3 to 5%".
_RANGE = r"-\d| (?i:to|bis) [+-]?\d"
_UNITS = (
    "percent|per cent|percentage|basis|bps|pp|cents?|k|m|mn|mln|bn|thousand|millions?|billions?|"
    "trillions?|prozent|prozentpunkte?|teur|tsd|tausend|mio|mrd|millionen|milliarden?"
)
_AFTER_NUMBER = re.compile(
    rf"(?!\w|[.,']?\d| \d{{3}}(?!\d)|{_RANGE}| ?[%\u2030]|[- ](?i:{_UNITS})\b)"
)
_AFTER_SIGN = re.compile(rf"(?!\d|{_RANGE})")

type ReportTexts = dict[ReportMark, dict[str, str]]


def of_report(documents: Sequence[Document], mark: ReportMark) -> list[Document]:
    return [document for document in documents if document.report is mark]


def can_compare(documents: Sequence[Document]) -> bool:
    return all(of_report(documents, mark) for mark in ReportMark)


def build_changes_prompt(
    documents: Sequence[Document], material: Material, instructions: Sequence[Instruction] = ()
) -> Prompt:
    """The material holds the two reports and nothing else."""
    which = " ".join(
        f"The {mark} report: {', '.join(document.name for document in of_report(documents, mark))}."
        for mark in (ReportMark.EARLIER, ReportMark.NEWEST)
    )
    return Prompt(
        system=system_text(
            TASK,
            f"{RULES}\n\n{which}",
            material.mark,
            SCHEMA,
            told_to(Role.CHANGES, instructions),
        ),
        user=material.text,
        schema_name="changes",
        schema=SCHEMA,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )


def _none_is_empty(value: str | None) -> str:
    return one_line(storable(value or ""))


class _Finding(BaseModel):
    kind: ChangeKind
    direction: Direction
    # Line breaks could make a part of it look like something else than the agent's sentence.
    text: Annotated[Text, AfterValidator(one_line)]
    old: Annotated[str | None, AfterValidator(_none_is_empty)] = ""
    new: Annotated[str | None, AfterValidator(_none_is_empty)] = ""


class _Changes(BaseModel):
    changes: list[_Finding]


def texts_of(documents: Sequence[Document]) -> ReportTexts:
    """The texts of both reports as quotes are looked up in them. It takes a while for long ones,
    so once for all agents is enough."""
    return {
        mark: {d.name: _one_shape(d.text) for d in of_report(documents, mark)}
        for mark in ReportMark
    }


def read_changes(text: str, texts: ReportTexts) -> Findings:
    """Without the findings that plain code can disprove, which are counted."""
    found = parse(_Changes, text).changes
    kept = [claim for finding in found if (claim := _checked(finding, texts)) is not None]
    return Findings(tuple(without_repeats(kept)), dropped=len(found) - len(kept))


def without_repeats(claims: Iterable[Claim]) -> list[Claim]:
    """The same passages once more add nothing, whoever names them. The first one stays."""
    first: dict[tuple[str, str], Claim] = {}
    for claim in claims:
        if claim.change:
            before, after = claim.change.before, claim.change.after
            passages = (_bare(before.text if before else ""), _bare(after.text if after else ""))
            first.setdefault(passages, claim)
    return list(first.values())


def _checked(finding: _Finding, texts: ReportTexts) -> Claim | None:
    old, new = finding.old or "", finding.new or ""
    before = _find(old, texts[ReportMark.EARLIER])
    after = _find(new, texts[ReportMark.NEWEST])
    if (old and before is None) or (new and after is None):
        return None  # Not what the report says.
    source = after or before
    if source is None or _bare(old) == _bare(new):
        return None
    still_there = not old or _find(old, texts[ReportMark.NEWEST])
    there_before = not new or _find(new, texts[ReportMark.EARLIER])
    if still_there and there_before:
        return None  # Nothing is gone and nothing is new.
    change = Change(finding.kind, finding.direction, before, after)
    return Claim(finding.text, source.document, Role.CHANGES, change)


def _find(quote: str, texts: dict[str, str]) -> Passage | None:
    """Whole words and whole numbers only: "cannot" holds no "not", and "-1.5%" no "5"."""
    wanted = _bare(quote)
    if sum(any(map(str.isalnum, word)) for word in wanted.split()) < FEWEST_WORDS:
        return None
    return next(
        (Passage(quote, name) for name, text in texts.items() if _is_in(wanted, text)), None
    )


def _is_in(wanted: str, text: str) -> bool:
    before, after = _before(wanted), _after(wanted)
    # Much faster than one pattern for all: there can be 100 quotes and 100,000 characters.
    place = text.find(wanted)
    while place >= 0:
        if before.match(text, place) and after.match(text, place + len(wanted)):
            return True
        place = text.find(wanted, place + 1)
    return False


def _before(wanted: str) -> re.Pattern[str]:
    if re.match(r"-\d", wanted):
        return _BEFORE_MINUS
    return _BEFORE_NUMBER if re.match(rf"[.,%{_MONEY}]?\d|%", wanted) else _BEFORE_WORD


def _after(wanted: str) -> re.Pattern[str]:
    if wanted[-1].isdigit():
        return _AFTER_NUMBER
    return _AFTER_SIGN if re.search(r"\d ?[%.,]$", wanted) else _BETWEEN_WORDS


def _bare(quote: str) -> str:
    """Some models put quotation marks around a quote."""
    return _one_shape(quote).strip("\"' ")


def _one_shape(text: str) -> str:
    """Spaces and the shape of quotation marks and dashes make no difference."""
    text = " ".join(_INVISIBLE.sub("", text).split())
    return _DASHES.sub("-", _SINGLE_QUOTES.sub("'", _DOUBLE_QUOTES.sub('"', text)))


def as_stored(claim: Claim) -> dict[str, Any]:
    """As it is kept with the agent, and shown."""
    stored: dict[str, Any] = {"text": claim.text, "document": claim.document}
    if claim.change:
        change = claim.change
        stored["change"] = {
            "kind": change.kind,
            "direction": change.direction,
            **{
                name: passage and {"text": passage.text, "document": passage.document}
                for name, passage in (("before", change.before), ("after", change.after))
            },
        }
    return stored
