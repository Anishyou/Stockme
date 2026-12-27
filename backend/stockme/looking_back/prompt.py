"""What the agent that looks back is told. Raise LOOK_BACK_VERSION with every change of wording:
it is stored with each look back.

Its answer reaches no agent of a run by itself. So this may name the result, which nothing in
forecasting/ ever does. Only the owner can make an instruction of an idea, by saving it as text of
their own, see api/ideas.py.
"""

import json
import secrets
from collections.abc import Sequence
from datetime import UTC
from decimal import Decimal
from typing import Any

from stockme.forecasting.instructions import WHOLE_TEAM
from stockme.forecasting.pipeline import ANALYSTS
from stockme.forecasting.plan import Document
from stockme.forecasting.prompts import (
    MAX_OUTPUT_TOKENS,
    describe,
    describe_document,
    fence,
    json_object,
    one_line,
    show_passages,
    warn_of_strangers,
)
from stockme.lab.counting import Call
from stockme.looking_back.causes import CAUSES, MEANINGS
from stockme.looking_back.material import JudgeSaid, KnownClaim, Material
from stockme.models import PriceResult, ReportMark, Role
from stockme.providers import Prompt

LOOK_BACK_VERSION = "b2"

TASK = (
    "You look back on one forecast after its result is known. A team of agents made it, and the "
    "owner of the team reads what you write, to see why it turned out as it did. Whether the "
    "forecast was right has been worked out already and is given below. Do not judge that again."
    "\n\n"
    "Each block of the material begins with where it belongs. 'Known before the lock' is what the "
    "team had. 'Published after the lock' came later: the team could not know it, so never blame "
    "the team for missing it. It only helps you to see what decided the result. Passages of "
    "a company's reports that follow a claim belong to that claim. Where a text says that its rest "
    "is left out, the team may have read more than you, so do not say that it lacks something."
)
EXPLANATION_RULES = (
    "First write the explanation: two to four plain sentences on what decided the result, and "
    "which arguments of the team held up and which did not. If the material does not show what "
    "decided it, say so instead of guessing."
)
FAIR_CAUSES = (
    "One wrong forecast proves little: whoever says 70% is wrong three times in ten and has done "
    "nothing wrong. That it could not be known, or that nothing was missed, are full answers and "
    "not excuses. Do not look for a mistake only because the forecast was wrong."
)
POINTS_RULES = (
    "Then give up to six points that support your explanation, each in one sentence. Name the one "
    "claim or document that it rests on, such as C2, D1 or L3. Leave out whatever none of them "
    "supports. An empty list is a valid answer."
)
IDEA_RULES = (
    "Last, you may give at most one idea for the team: what to change, for which of its agents, "
    "and what effect to expect. Only if it would also help with other forecasts, and not only with "
    "this one. An empty list is a valid answer, and often the best one."
)


def build_prompt(material: Material) -> Prompt:
    # New each time: nobody who wrote a document or a claim can know it.
    mark = secrets.token_hex(8)
    schema = answer_schema(material.call, material.names, material.roles)
    causes = "\n".join(f"- {cause}: {MEANINGS[cause][1]}" for cause in CAUSES[material.call])
    rules = [
        TASK,
        EXPLANATION_RULES,
        f"Then name one cause:\n{causes}",
        *([] if material.call is Call.RIGHT else [FAIR_CAUSES]),
        POINTS_RULES,
        *([IDEA_RULES] if material.call is Call.WRONG else []),
        warn_of_strangers(mark),
        "Use only the material and general knowledge. Do not mention prices or odds of prediction "
        "markets.",
        f"Answer only with JSON that fits this schema:\n{json.dumps(schema)}",
    ]
    return Prompt(
        system="\n\n".join(rules),
        user="\n\n".join(
            [describe(material.case), _say_what_happened(material), *_blocks(mark, material)]
        ),
        schema_name="look_back",
        schema=schema,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )


def answer_schema(call: Call, names: Sequence[str], roles: Sequence[Role]) -> dict[str, Any]:
    text = {"type": "string"}
    # Without a claim or document, every point is dropped. A list of no names is no valid schema.
    source = {"type": "string", "enum": list(names)} if names else text
    answer: dict[str, Any] = {
        "explanation": text,
        "cause": {"type": "string", "enum": [str(cause) for cause in CAUSES[call]]},
        "points": {"type": "array", "items": json_object({"text": text, "source": source})},
    }
    if call is Call.WRONG:
        agent = {"type": "string", "enum": [*map(str, roles), WHOLE_TEAM]}
        idea = json_object({"change": text, "agent": agent, "effect": text})
        answer["ideas"] = {"type": "array", "items": idea}
    return json_object(answer)


def _say_what_happened(material: Material) -> str:
    side = {
        Call.RIGHT: "The forecast was on the right side.",
        Call.WRONG: "The forecast was on the wrong side.",
        Call.NO_CALL: "At exactly 50%, the forecast took no side.",
    }[material.call]
    given = material.chance if material.answer else 1 - material.chance
    return "\n".join(
        [
            f"You look back on: question {material.question}",
            f"Locked: {material.locked_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC",
            f"The forecast: {_percent(material.chance)} for yes, the median of its judges",
            f"The result: {_say_result(material)}",
            f"So the answer is {'yes' if material.answer else 'no'}. The team had given this a "
            f"chance of {_percent(given)}. {side}",
        ]
    )


def _say_result(material: Material) -> str:
    result = material.result
    if isinstance(result, PriceResult):
        shares = "" if result.shares == 1 else f", after a split into {result.shares.normalize():f}"
        return f"the share closed at {result.close} {result.currency}{shares}"
    if result.reported_eps is not None:
        return (
            f"the company reported {result.reported_eps} {result.currency} per share "
            f"({result.eps_basis} basis)"
        )
    return (
        f"the share price changed by {result.share_change_pct}% and the {result.index_name} by "
        f"{result.index_change_pct}%"
    )


def _blocks(mark: str, material: Material) -> list[str]:
    later = [describe_document(document) for document in material.later]
    sources = {document.name: document for document in material.known}
    return [
        *(_show_claim(mark, claim, sources) for claim in material.claims),
        *(
            fence(mark, f"Known before the lock\n{_describe_judge(judge)}")
            for judge in material.judges
        ),
        *(
            fence(mark, f"{_who_knew(document, material)}\n{describe_document(document)}")
            for document in material.known
        ),
        *(fence(mark, f"Published after the lock\n{block}") for block in later),
        *([] if later else ["Nothing that was published after the lock is stored."]),
    ]


def _who_knew(document: Document, material: Material) -> str:
    """The analysts never see the earlier report, so none of them can have overlooked it."""
    if document.report is ReportMark.EARLIER and set(ANALYSTS) & set(material.roles):
        return "Known before the lock, but of the team only to the changes agent"
    return "Known before the lock"


def _show_claim(mark: str, claim: KnownClaim, sources: dict[str, Document]) -> str:
    """Like the team has read it, with the passages in fences of their own, see show_passages()."""
    source, change = claim.document, claim.change
    lines = [
        "Known before the lock",
        f"Claim {claim.name} by the {claim.role} agent",
        f"Its source: document {source.name}, {one_line(source.title)}",
        *([f"Kind: {change.kind}. For the company: {change.direction}."] if change else []),
    ]
    said = fence(mark, "\n".join([*lines, "", claim.text]))
    return said if change is None else "\n".join([said, *show_passages(mark, change, sources)])


def _describe_judge(judge: JudgeSaid) -> str:
    return (
        f"Judge {judge.position} gave {_percent(judge.chance)} for yes, with this reason\n\n"
        f"{judge.reason or 'None.'}"
    )


def _percent(chance: Decimal) -> str:
    return f"{(chance * 100).normalize():f}%"
