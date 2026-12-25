"""What the agent that compares two reports is told, and which of its findings are kept.

Whatever a finding quotes is looked up here: each passage has to stand word for word in the right
report. PROMPT_VERSION and PRICE_PROMPT_VERSION cover this wording as well, so a change of it needs
a new version of both. See docs/specs/039-what-changed.md.
"""

import re
from collections.abc import Sequence
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel

from stockme.forecasting.answers import Findings, Text, parse, storable
from stockme.forecasting.plan import Change, Claim, Document, Passage
from stockme.forecasting.prompts import (
    MAX_OUTPUT_TOKENS,
    Material,
    json_object,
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


def of_report(documents: Sequence[Document], mark: ReportMark) -> list[Document]:
    return [document for document in documents if document.report is mark]


def can_compare(documents: Sequence[Document]) -> bool:
    return all(of_report(documents, mark) for mark in ReportMark)


def build_changes_prompt(documents: Sequence[Document], material: Material) -> Prompt:
    """The material holds the two reports and nothing else."""
    which = " ".join(
        f"The {mark} report: {', '.join(document.name for document in of_report(documents, mark))}."
        for mark in (ReportMark.EARLIER, ReportMark.NEWEST)
    )
    return Prompt(
        system=system_text(TASK, f"{RULES}\n\n{which}", material.mark, SCHEMA),
        user=material.text,
        schema_name="changes",
        schema=SCHEMA,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )


def _none_is_empty(value: str | None) -> str:
    return " ".join(storable(value or "").split())


class _Finding(BaseModel):
    kind: ChangeKind
    direction: Direction
    text: Text
    old: Annotated[str | None, AfterValidator(_none_is_empty)] = ""
    new: Annotated[str | None, AfterValidator(_none_is_empty)] = ""


class _Changes(BaseModel):
    changes: list[_Finding]


def read_changes(text: str, documents: Sequence[Document]) -> Findings:
    """Without the findings that plain code can disprove, which are counted."""
    texts = {
        mark: {d.name: _one_shape(d.text) for d in of_report(documents, mark)}
        for mark in ReportMark
    }
    found = parse(_Changes, text).changes
    kept = [claim for finding in found if (claim := _checked(finding, texts)) is not None]
    return Findings(tuple(kept), dropped=len(found) - len(kept))


def _checked(finding: _Finding, texts: dict[ReportMark, dict[str, str]]) -> Claim | None:
    old, new = finding.old or "", finding.new or ""
    before = _find(old, texts[ReportMark.EARLIER])
    after = _find(new, texts[ReportMark.NEWEST])
    if (old and before is None) or (new and after is None):
        return None  # Not what the report says.
    source = after or before
    if source is None or _one_shape(old) == _one_shape(new):
        return None
    if before is None and _find(new, texts[ReportMark.EARLIER]):
        return None  # Said to be new, but the earlier report has it too.
    if after is None and _find(old, texts[ReportMark.NEWEST]):
        return None  # Said to be gone, but it is still there.
    change = Change(finding.kind, finding.direction, before, after)
    return Claim(finding.text, source.document, Role.CHANGES, change)


def _find(quote: str, texts: dict[str, str]) -> Passage | None:
    """Whole words only, or "cannot" would hold a "not"."""
    wanted = _one_shape(quote).strip("\"' ")  # Some models put marks around a quote.
    if len(wanted.split()) < FEWEST_WORDS:
        return None
    begin = r"(?<!\w)" if wanted[0].isalnum() else ""
    end = r"(?!\w)" if wanted[-1].isalnum() else ""
    pattern = re.compile(begin + re.escape(wanted) + end)
    return next(
        (Passage(quote, name) for name, text in texts.items() if pattern.search(text)), None
    )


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
