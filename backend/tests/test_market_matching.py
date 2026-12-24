"""Which market asks the same question as a forecast. The answers were sent by
Polymarket: each file in fixtures/polymarket says when and to which request."""

import copy
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from stockme.markets import MarketPrice, MarketStatus, Polymarket, is_thin
from stockme.markets.polymarket import Asked, Found, choose, same_figure
from stockme.sources import Http

FIXTURES = Path(__file__).parent / "fixtures" / "polymarket"


def saved_answer(name: str) -> dict[str, Any]:
    answer: dict[str, Any] = json.loads((FIXTURES / f"{name}.json").read_text())["answer"]
    return answer


def changed(name: str = "open", *, event: Any = None, market: Any = None) -> list[dict[str, Any]]:
    """The events of a saved answer, with some fields replaced."""
    found = copy.deepcopy(saved_answer(name)["events"])
    found[0].update(event or {})
    found[0]["markets"][0].update(market or {})
    return found


NVIDIA = Asked(
    ticker="NVDA",
    country="US",
    period="2026-Q4",
    eps_estimate=Decimal("2.9400"),
    eps_basis="adjusted",
    currency="USD",
    report_at=datetime(2027, 2, 24, 21, 20, tzinfo=UTC),
    locked_at=datetime(2027, 2, 20, tzinfo=UTC),
)
AMD = replace(
    NVIDIA,
    ticker="AMD",
    eps_estimate=Decimal("2.98"),
    report_at=datetime(2027, 2, 2, tzinfo=UTC),
    locked_at=datetime(2027, 1, 20, tzinfo=UTC),
)
PFIZER = replace(
    NVIDIA,
    ticker="PFE",
    period="2026-Q3",
    eps_estimate=Decimal("0.74"),
    report_at=datetime(2026, 11, 3, 12, tzinfo=UTC),
    locked_at=datetime(2026, 11, 2, tzinfo=UTC),
)


def test_a_market_with_the_same_question() -> None:
    assert choose(saved_answer("open")["events"], NVIDIA) == Found(
        MarketStatus.SAVED,
        price=Decimal("0.765"),
        bid=Decimal("0.75"),
        ask=Decimal("0.78"),
        volume=Decimal("2460.637843"),
        liquidity=Decimal("4004.63431108"),
        url="https://polymarket.com/event/will-nvidia-nvda-beat-q4-fy2027-quarterly-earnings",
        question="Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?",
        eps=Decimal("2.94"),
        eps_basis="adjusted",
    )


def test_a_closed_market_has_no_price() -> None:
    found = choose(saved_answer("closed")["events"], PFIZER)
    assert (found.status, found.price, found.eps) == (MarketStatus.CLOSED, None, Decimal("0.74"))
    assert found.url


def test_no_market() -> None:
    columbia = replace(NVIDIA, ticker="COLM")
    assert choose(saved_answer("none")["events"], columbia) == Found(MarketStatus.NO_MARKET)


@pytest.mark.parametrize(
    "difference",
    [
        {"eps_estimate": Decimal("2.95")},
        {"eps_estimate": Decimal("2.93")},
        {"eps_estimate": Decimal("2.9399")},
        {"eps_estimate": Decimal("-2.94")},
        {"eps_estimate": Decimal("NaN")},
        {"eps_basis": "gaap"},
        {"eps_basis": "ifrs"},
    ],
)
def test_another_figure_or_basis_is_another_question(difference: dict[str, Any]) -> None:
    found = choose(saved_answer("open")["events"], replace(NVIDIA, **difference))
    assert (found.status, found.price) == (MarketStatus.OTHER_QUESTION, None)
    # Enough to see why.
    assert (found.eps, found.eps_basis) == (Decimal("2.94"), "adjusted")
    assert found.url


@pytest.mark.parametrize("ticker", ["NVD", "VDA", "NVDAX", "COLM"])
def test_another_company(ticker: str) -> None:
    found = choose(saved_answer("open")["events"], replace(NVIDIA, ticker=ticker))
    assert found.status == MarketStatus.NO_MARKET


@pytest.mark.parametrize(("days", "same"), [(-15, False), (-13, True), (13, True), (15, False)])
def test_another_report(days: int, same: bool) -> None:
    expected = datetime(2027, 2, 23, 22, tzinfo=UTC)
    asked = replace(NVIDIA, report_at=expected + timedelta(days=days), locked_at=NVIDIA.locked_at)
    status = choose(saved_answer("open")["events"], asked).status
    assert status == (MarketStatus.SAVED if same else MarketStatus.NO_MARKET)


def test_a_quarter_in_the_title_must_be_ours() -> None:
    events = saved_answer("open_thin")["events"]  # "Q4 2026", without a fiscal year.
    assert choose(events, AMD).status == MarketStatus.SAVED
    other = replace(AMD, period="2027-Q1")
    assert choose(events, other).status == MarketStatus.OTHER_QUESTION


@pytest.mark.parametrize(
    ("figure", "estimate", "same"),
    [
        ("1.45", "1.4500", True),
        ("1.45", "1.4532", True),  # Both are beaten by 1.46 and missed by 1.45.
        ("1.46", "1.4582", False),  # A result of 1.46 beats only the estimate.
        ("1.45", "1.4582", True),
        ("1.45", "1.4499", False),
        ("-0.61", "-0.6100", True),
        ("-0.61", "-0.6145", False),  # A result of -0.61 beats only the estimate.
        ("-0.62", "-0.6145", True),
        ("0.00", "-0.0001", False),
    ],
)
def test_the_same_figure_means_the_same_answer(figure: str, estimate: str, same: bool) -> None:
    eps, ours = Decimal(figure), Decimal(estimate)
    assert same_figure(eps, ours) is same
    results = [Decimal(cents) / 100 for cents in range(-200, 201)]
    assert all((r > eps) == (r > ours) for r in results) is same


@pytest.mark.parametrize(
    ("event", "market"),
    [
        ({}, {"closed": True}),
        ({}, {"active": False}),
        ({}, {"acceptingOrders": False}),
        # The report it waits for should be out, so it may know the result.
        ({"endDate": "2027-02-19T22:00:00Z"}, {}),
    ],
)
def test_a_market_that_no_longer_counts(event: Any, market: Any) -> None:
    found = choose(changed(event=event, market=market), NVIDIA)
    assert (found.status, found.price) == (MarketStatus.CLOSED, None)


@pytest.mark.parametrize(
    ("volume", "last_trade", "status"),
    [
        ("0", 0.75, "no_trades"),
        (None, None, "no_trades"),
        (None, 0, "no_trades"),
        (None, 0.75, "failed"),  # Somebody has traded, but nobody says how much.
    ],
)
def test_without_a_trade_there_is_no_price(
    volume: str | None, last_trade: float | None, status: str
) -> None:
    untouched = {"volume": volume, "lastTradePrice": last_trade, "bestBid": None}
    found = choose(changed(market=untouched), NVIDIA)
    assert (found.status, found.price) == (status, None)


def test_a_new_market_leaves_out_volume_and_last_trade() -> None:
    events = changed()
    del events[0]["markets"][0]["volume"], events[0]["markets"][0]["lastTradePrice"]
    assert choose(events, NVIDIA).status == MarketStatus.NO_TRADES


def test_the_price_is_the_one_of_yes() -> None:
    turned = {"outcomes": '["No", "Yes"]', "outcomePrices": '["0.235", "0.765"]'}
    assert choose(changed(market=turned), NVIDIA).price == Decimal("0.765")


def rule(text: str) -> dict[str, str]:
    description = saved_answer("open")["events"][0]["markets"][0]["description"]
    assert "EPS greater than $2.94 for" in description
    return {"description": description.replace("EPS greater than $2.94 for", text)}


def test_only_a_rule_that_we_know_counts() -> None:
    at_least = choose(changed(market=rule("EPS of at least $2.94 for")), NVIDIA)
    assert (at_least.status, at_least.eps) == (MarketStatus.OTHER_QUESTION, None)
    less = choose(changed(market=rule("EPS less than $2.94 for")), NVIDIA)
    assert (less.status, less.eps) == (MarketStatus.OTHER_QUESTION, None)
    # Also when the count of rules comes out right by accident.
    remark = rule("EPS less than $2.94 for")["description"] + "\nNothing greater than that."
    assert choose(changed(market={"description": remark}), NVIDIA).eps is None
    euros = choose(changed(market=rule("EPS greater than €2.94 for")), NVIDIA)
    assert euros.status == MarketStatus.OTHER_QUESTION

    loss = changed(market=rule("EPS greater than $-0.61 for"))
    assert choose(loss, replace(NVIDIA, eps_estimate=Decimal("-0.61"))).eps == Decimal("-0.61")
    large = changed(market=rule("EPS greater than $1,234.50 for"))
    berkshire = replace(NVIDIA, eps_estimate=Decimal("1234.50"))
    assert choose(large, berkshire).status == MarketStatus.SAVED


@pytest.mark.parametrize(
    "update",
    [
        'This market will resolve to "Yes" if Nvidia reports non-GAAP EPS greater than $3.10 '
        "for the relevant quarter in its next quarterly earnings release.",
        # The same with a figure that the known form does not allow.
        'This market will resolve to "Yes" if Nvidia reports non-GAAP EPS greater than '
        f"${'9' * 40} for the relevant quarter in its next quarterly earnings release.",
        "The figure to beat is now greater than $3.10.",
        "This market resolves to Yes from $3.10 on.",
    ],
)
@pytest.mark.parametrize("first", [False, True])
def test_a_second_rule_leaves_a_doubt(update: str, first: bool) -> None:
    text = saved_answer("open")["events"][0]["markets"][0]["description"]
    both = f"Update: {update}\n\n{text}" if first else f"{text}\nUpdate: {update}"
    found = choose(changed(market={"description": both}), NVIDIA)
    assert (found.status, found.price) == (MarketStatus.OTHER_QUESTION, None)


@pytest.mark.parametrize(
    "title",
    [
        "Will Intel (INTC) beat Nvidia (NVDA)?",
        "Will Nvidia (NVDA) beat Intel (INTC)?",
        "Will Nvidia (NVDA) beat quarterly earnings? (GAAP)",
        "Will Nvidia (NVDA) (NVDA) beat quarterly earnings?",
    ],
)
def test_a_title_names_one_company(title: str) -> None:
    found = choose(changed(event={"title": title}), NVIDIA)
    assert (found.status, found.price) == (MarketStatus.OTHER_QUESTION, None)


@pytest.mark.parametrize("figure", ["9" * 40, "9" * 14, "9" * 10, "2." + "9" * 40, "-" + "9" * 14])
def test_a_figure_beyond_reason_does_not_hide_a_good_market(figure: str) -> None:
    odd = changed(market=rule(f"EPS greater than ${figure} for"))
    assert choose(odd, NVIDIA).status == MarketStatus.OTHER_QUESTION
    assert choose([*odd, *changed()], NVIDIA).status == MarketStatus.SAVED


@pytest.mark.parametrize(
    ("event", "market"),
    [
        ({"slug": "../elsewhere"}, {}),
        ({"markets": None}, {}),
        ({}, {"outcomes": '["Up", "Down"]'}),
        ({}, {"outcomePrices": '["0.5"]'}),
        ({}, {"outcomePrices": '["NaN", "NaN"]'}),
        ({}, {"outcomePrices": '["1.2", "-0.2"]'}),
        ({}, {"outcomePrices": "?"}),
        ({}, {"volume": "NaN"}),
        ({}, {"volume": "Infinity"}),
        ({}, {"volume": "-1"}),
        ({}, {"bestBid": float("nan")}),
        ({}, {"question": "a\x00b"}),
    ],
)
def test_an_odd_entry_is_a_failure_but_does_not_hide_a_good_one(event: Any, market: Any) -> None:
    odd = changed(market=market)
    odd[0].update(event)
    assert choose(odd, NVIDIA) == Found(MarketStatus.FAILED)
    assert choose([*odd, *changed()], NVIDIA).status == MarketStatus.SAVED


def test_of_two_markets_with_the_same_question_the_busier_one_counts() -> None:
    quiet = changed(market={"volume": "10", "outcomePrices": '["0.2", "0.8"]'})
    other = changed(market=rule("EPS greater than $3.10 for"))
    assert choose([*quiet, *changed(), *other], NVIDIA).price == Decimal("0.765")


def price_of(events: list[dict[str, Any]], asked: Asked) -> MarketPrice:
    found = choose(events, asked)
    assert found.status == MarketStatus.SAVED
    return MarketPrice(forecast_id=1, **vars(found))


def test_little_trading_is_flagged() -> None:
    assert not is_thin(price_of(changed(), NVIDIA))
    # Bids at 7 cents, offers at 67.
    assert is_thin(price_of(saved_answer("open_thin")["events"], AMD))
    for change in (
        {"volume": "999.99"},
        {"liquidity": "499.99"},
        {"liquidity": None},
        {"bestBid": 0.67},
        {"bestBid": None},
        {"bestAsk": None},
    ):
        assert is_thin(price_of(changed(market=change), NVIDIA)), change


async def test_the_request_finds_the_market_and_says_nothing_else() -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=saved_answer("open"))

    http = Http(httpx.MockTransport(answer))
    polymarket = Polymarket(http)
    assert (await polymarket.look_up(NVIDIA)).status == MarketStatus.SAVED
    [request] = requests
    assert (request.method, request.url.host) == ("GET", "gamma-api.polymarket.com")
    assert request.url.path == "/events/keyset"
    # Neither our estimate nor our forecast leaves the house.
    assert dict(request.url.params) == {
        "tag_slug": "earnings",
        "title_search": "(NVDA)",
        "end_date_min": "2027-02-10T21:20:00Z",
        "end_date_max": "2027-03-10T21:20:00Z",
        "limit": "20",
    }

    for difference in ({"country": "DE"}, {"currency": "EUR"}, {"period": "2026-FY"}):
        found = await polymarket.look_up(replace(NVIDIA, **difference))
        assert found == Found(MarketStatus.NOT_COVERED)
    assert len(requests) == 1
    await http.close()
