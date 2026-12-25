"""The fixed list of causes, so that plain code can count them."""

from collections.abc import Mapping

from stockme.lab.counting import Call
from stockme.models import Cause

# What the pages say, and what the agent is told that it means.
MEANINGS: Mapping[Cause, tuple[str, str]] = {
    Cause.NOT_KNOWABLE: (
        "It could not be known at the lock",
        "What decided the result only happened, or only became public, after the lock.",
    ),
    Cause.NOTHING_MISSED: (
        "Nothing was missed: a 70% forecast is wrong three times in ten",
        "The reasons were sound and the chance was fair. The less likely side came true, as it "
        "has to from time to time.",
    ),
    Cause.OVERLOOKED: (
        "It was in the documents, and no agent mentioned it",
        "A document from before the lock says what decided the result, but it is in no claim and "
        "in no reason of a judge.",
    ),
    Cause.WEIGHED_WRONGLY: (
        "The facts were known, but weighed wrongly",
        "The team mentioned what decided the result, but gave it too little weight, or something "
        "else too much.",
    ),
    Cause.WRONG_FACTS: (
        "The team relied on something wrong or out of date",
        "A claim that carried the forecast says something else than its document, or had been "
        "overtaken by the time of the lock.",
    ),
    Cause.NOT_AMONG_DOCUMENTS: (
        "It was public, but not among the documents",
        "Something published before the lock would have told, and the team was not given it. "
        "The material has to show that it was public by then.",
    ),
    Cause.TOO_SURE: (
        "The team was surer than its reasons allowed",
        "The reasons pointed both ways, and the chance was still far from 50%.",
    ),
    Cause.ARGUMENTS_HELD: (
        "The arguments of the team held up",
        "What the team expected to decide the result did decide it.",
    ),
    Cause.RIGHT_BY_LUCK: (
        "It was right for another reason than the team gave",
        "The side was right, but what decided the result was not what the team argued.",
    ),
    Cause.SOMETHING_ELSE: (
        "Something else",
        "None of the others fits. The explanation says what it was.",
    ),
}

# Only the first is a full answer for both, and the fake provider always gives the first one.
_AFTER_A_WRONG_CALL = (
    Cause.NOT_KNOWABLE,
    Cause.NOTHING_MISSED,
    Cause.OVERLOOKED,
    Cause.WEIGHED_WRONGLY,
    Cause.WRONG_FACTS,
    Cause.NOT_AMONG_DOCUMENTS,
    Cause.TOO_SURE,
    Cause.SOMETHING_ELSE,
)
_AFTER_A_RIGHT_CALL = (Cause.ARGUMENTS_HELD, Cause.RIGHT_BY_LUCK, Cause.SOMETHING_ELSE)
_AFTER_NO_CALL = tuple(cause for cause in _AFTER_A_WRONG_CALL if cause is not Cause.TOO_SURE)

CAUSES: Mapping[Call, tuple[Cause, ...]] = {
    Call.RIGHT: _AFTER_A_RIGHT_CALL,
    Call.WRONG: _AFTER_A_WRONG_CALL,
    Call.NO_CALL: _AFTER_NO_CALL,
}


def say(cause: Cause) -> str:
    return MEANINGS[cause][0]
