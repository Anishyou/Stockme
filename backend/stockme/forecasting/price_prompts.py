"""What agents are told about a question on the share price.

Raise PRICE_PROMPT_VERSION with every change of wording, as for earnings in prompts.py.
Its "p" keeps the two apart: a version in the Lab is about one kind of question.

The level and the last close belong to the question and are stored with it. How the share moved
before comes as a document, see sources/price_history.py. Never add the price of a prediction
market.
"""

from datetime import UTC

from stockme.forecasting.plan import PriceCase
from stockme.models import Country, Question, Role
from stockme.questions.calendar import EXCHANGES

PRICE_PROMPT_VERSION = "p2"

TASKS = {
    Role.FILINGS: (
        "You read company filings and official reports. Find what they say about results, "
        "guidance, debt, share buybacks, new shares and known risks that could move the share "
        "price up to the day asked about."
    ),
    Role.NEWS: (
        "You read news. Find recent events, and dates that fall before the day asked about, "
        "that could move the share price, and signs of what the market already expects."
    ),
    Role.NUMBERS: (
        "You check numbers. Find figures that bear on what the company is worth, compare them "
        "with earlier periods and with what was expected, and point out where they do not fit "
        "together. If there is a history of the share price, say how it moved lately and how "
        "much it usually moves in the time up to the day asked about."
    ),
    Role.BULL: (
        "You argue that the share will close above the level. Make the strongest honest case "
        "that the material supports."
    ),
    Role.BEAR: (
        "You argue that the share will not close above the level. Make the strongest honest "
        "case that the material supports."
    ),
    Role.JUDGE: (
        "You forecast. Weigh the material, think about how often shares close above such a "
        "level after such a time in general, and about how much of the material the price "
        "already reflects, and answer with calibrated chances."
    ),
}


def describe(case: PriceCase) -> str:
    level = f"{case.level:.4f} {case.currency}"
    return "\n".join(
        [
            f"Company: {case.company} ({case.ticker}, {case.country})",
            f"Exchange: {EXCHANGES[Country(case.country)].name}",
            f"Day asked about: {case.day}",
            f"Level: {level}",
            f"Last close when the question was asked: {case.last_close:.4f} {case.currency} "
            f"on {case.last_close_day}",
            f"Start date of this forecast: {case.started_at.astimezone(UTC):%Y-%m-%d}",
            f"Question {Question.CLOSES_ABOVE}: will the official closing price of one share on "
            f"{case.day} be above {level}? Exactly the level counts as no. Dividends are not "
            f"added back. Level and last close count in the shares of {case.last_close_day}. If "
            "the shares are split after that day, both are adjusted to match.",
        ]
    )
