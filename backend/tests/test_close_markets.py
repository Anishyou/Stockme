"""Which market asks the same question about a close. The answers were sent by Polymarket,
see fixtures/polymarket."""

import copy
import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from stockme.markets import MarketStatus, Polymarket
from stockme.markets.answers import Found
from stockme.markets.close_markets import AskedClose, choose_close, list_open
from stockme.sources import Http
from tests.test_market_matching import saved_answer

MONTH, WEEK, DAY = 0, 1, 2  # The pages of the saved answer, by their form.
ASKED = AskedClose("MSFT", "US", "USD", date(2026, 12, 31), Decimal("480.0000"))


def pages(name: str = "closes_msft") -> list[dict[str, Any]]:
    return copy.deepcopy(saved_answer(name)["events"])


def changed(page: int = MONTH, market: int = 1, **changes: Any) -> list[dict[str, Any]]:
    """One page whose title or end is replaced, or fields of one of its markets."""
    found = pages()[page]
    for key, value in changes.items():
        (found if key in ("title", "endDate") else found["markets"][market])[key] = value
    return [found]


def reworded(old: str, new: str, page: int = MONTH, market: int = 1) -> list[dict[str, Any]]:
    description = pages()[page]["markets"][market]["description"]
    assert old in description
    return changed(page, market, description=description.replace(old, new))


def test_a_market_with_the_same_day_and_level() -> None:
    assert choose_close(pages(), ASKED) == Found(
        MarketStatus.SAVED,
        price=Decimal("0.1945"),
        bid=Decimal("0.15"),
        ask=Decimal("0.239"),
        volume=Decimal("150.799419"),
        liquidity=choose_close(pages(), ASKED).liquidity,
        url="https://polymarket.com/event/msft-above-in-december-2026",
        question="Will Microsoft (MSFT) close above $480 end of December?",
        day=date(2026, 12, 31),
        level=Decimal(480),
    )


@pytest.mark.parametrize(
    "difference",
    [
        {"level": Decimal("480.01")},
        {"level": Decimal("479.9999")},
        {"day": date(2026, 12, 30)},
        {"day": date(2027, 1, 29)},
        {"ticker": "MSF"},
        {"ticker": "AAPL"},
    ],
)
def test_another_day_level_or_share_has_no_market(difference: dict[str, Any]) -> None:
    found = choose_close(pages() + pages("closes_other"), replace(ASKED, **difference))
    assert found == Found(MarketStatus.NO_MARKET)


def test_the_week_ends_on_its_last_trading_day() -> None:
    """25 December is a holiday. The page about Micron says that it ends then all the same."""
    [micron, *_] = pages("closes_other")
    assert micron["endDate"].startswith("2026-12-25")
    asked = AskedClose("MU", "US", "USD", date(2026, 12, 24), Decimal(760))
    assert choose_close([micron], asked).status == MarketStatus.SAVED
    christmas = replace(asked, day=date(2026, 12, 25))
    assert choose_close([micron], christmas).status == MarketStatus.NO_MARKET


def test_all_three_forms_are_understood() -> None:
    days = [{q.day for q in list_open([page], "MSFT")} for page in pages()]
    assert days == [{date(2026, 12, 31)}, {date(2026, 12, 24)}, {date(2026, 12, 24)}]


def test_ranges_and_older_rules_are_not_the_same_question() -> None:
    _, june, ranges = pages("closes_other")
    assert list_open([ranges], "AAPL") == []
    asked = AskedClose("MSFT", "US", "USD", date(2026, 6, 30), Decimal(375))
    found = choose_close([june], asked)
    assert (found.status, found.price) == (MarketStatus.OTHER_QUESTION, None)


@pytest.mark.parametrize(
    "events",
    [
        reworded("is higher than", "is higher than or equal to"),
        reworded("Microsoft Corporation (MSFT)", "Apple (AAPL)"),
        reworded("December 2026", "December 2027"),
        reworded("December 2026", "November 2026"),
        reworded('resolve to "No".\n', 'resolve to "Yes".\n'),
        reworded('equal, this market will resolve to "No".', "equal, it resolves 50-50."),
        changed(
            description=pages()[MONTH]["markets"][1]["description"]
            + '\nUpdate: this market resolves to "Yes" if it touches the price.'
        ),
        changed(description=""),
    ],
)
def test_one_word_can_make_it_another_question(events: list[dict[str, Any]]) -> None:
    found = choose_close(events, ASKED)
    assert (found.status, found.price) == (MarketStatus.OTHER_QUESTION, None)
    assert Decimal(480) not in {question.level for question in list_open(events, "MSFT")}


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"closed": True}, MarketStatus.CLOSED),
        ({"active": False}, MarketStatus.CLOSED),
        ({"acceptingOrders": False}, MarketStatus.CLOSED),
        ({"volume": "0"}, MarketStatus.NO_TRADES),
        ({"volume": None, "lastTradePrice": None}, MarketStatus.NO_TRADES),
        ({"outcomePrices": '["7", "1"]'}, MarketStatus.FAILED),
        ({"outcomes": '["Up", "Down"]'}, MarketStatus.FAILED),
    ],
)
def test_a_market_without_a_usable_price(changes: dict[str, Any], status: MarketStatus) -> None:
    found = choose_close(changed(**changes), ASKED)
    assert (found.status, found.price) == (status, None)


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "Will Microsoft (MSFT) close above ___ end of Smarch?"},
        {"title": "Will Microsoft (MSFT) close above ___ end of December? (AAPL)"},
        {"title": "Will Microsoft (MSFT) hit ___ in December?"},
        {"title": None},
        {"endDate": "2027-11-30T21:00:00Z"},
        {"endDate": None},
        {"question": "Will Microsoft (MSFT) close above $480 or so end of December?"},
    ],
)
def test_other_pages_do_not_count(changes: dict[str, Any]) -> None:
    found = choose_close(changed(**changes), ASKED)
    assert found.price is None
    assert found.status in (MarketStatus.NO_MARKET, MarketStatus.FAILED)


@pytest.mark.parametrize(
    ("end", "found"), [("2027-01-05T21:00:00Z", True), ("2027-01-06T21:00:00Z", False)]
)
def test_an_end_of_the_page_far_from_the_day_is_not_trusted(end: str, found: bool) -> None:
    """The day is 31 December 2026. A few days are ordinary around holidays."""
    days = {q.day.day for q in list_open(changed(endDate=end), "MSFT")}
    assert (31 in days) is found


def test_the_list_of_open_questions_holds_no_price() -> None:
    found = list_open(pages(), "MSFT")
    assert [(q.day.day, q.level, q.traded) for q in found] == [
        (24, Decimal(450), True),
        (24, Decimal(480), False),
        (31, Decimal(450), True),
        (31, Decimal(480), True),
        (31, Decimal(555), False),
    ]
    assert set(vars(found[0])) == {"day", "level", "traded"}
    assert list_open(changed(closed=True), "MSFT")[1].level == Decimal(555)


async def test_the_requests_say_nothing_about_us() -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=saved_answer("closes_msft"))

    http = Http(httpx.MockTransport(answer))
    polymarket = Polymarket(http)
    assert (await polymarket.look_up_close(ASKED)).status == MarketStatus.SAVED
    await polymarket.open_questions("MSFT", datetime(2026, 12, 24, 11, tzinfo=UTC))
    for difference in ({"country": "DE"}, {"currency": "EUR"}):
        found = await polymarket.look_up_close(replace(ASKED, **difference))
        assert found == Found(MarketStatus.NOT_COVERED)
    await http.close()

    shared = {"tag_slug": "multi-strikes", "title_search": "(MSFT)", "limit": "100"}
    assert [dict(request.url.params) for request in requests] == [
        # Neither the level nor our forecast leaves the house.
        {
            **shared,
            "end_date_min": "2026-12-26T00:00:00Z",
            "end_date_max": "2027-01-05T00:00:00Z",
        },
        {**shared, "end_date_min": "2026-12-22T11:00:00Z", "closed": "false"},
    ]
    assert json.dumps([str(request.url) for request in requests]).count("480") == 0
