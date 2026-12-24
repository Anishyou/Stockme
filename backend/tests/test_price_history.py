"""How the share price moved, as a document of a run. See docs/specs/033-past-prices.md."""

import re
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import islice
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from stockme import closing_prices
from stockme.closing_prices import DailyPrice
from stockme.config import Settings
from stockme.main import create_app
from stockme.providers import Prices, Rate
from stockme.sources.documents import Document
from stockme.sources.documents import store as store_document
from stockme.sources.models import Kind
from stockme.sources.price_history import PastPrices, price_history
from tests.helpers import ALL_ROLES, PaidFake, ScriptedFake, add_lineup
from tests.price_helpers import (
    LAST_DAY,
    NEW_YORK,
    add_microsoft,
    ask_price,
    every_day_one_percent,
    forecast_price,
)

DAYS = list(islice(NEW_YORK.ended_sessions(datetime.now(UTC)), 64))  # Newest first.


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake}, closes=closing_prices)
    async with app.router.lifespan_context(app):
        await app.state.recorder.close()
        yield app


async def store(app: FastAPI, prices: dict[date, tuple[str, str]], **owner: Any) -> None:
    async with app.state.sessions.begin() as session:
        session.add_all(
            DailyPrice(
                **owner,
                source="eodhd-prices",
                trading_day=day,
                close=Decimal(close),
                adjusted_close=Decimal(adjusted),
                currency="USD",
            )
            for day, (close, adjusted) in prices.items()
        )


def same(prices: dict[date, str]) -> dict[date, tuple[str, str]]:
    return {day: (close, close) for day, close in prices.items()}


async def history_of(app: FastAPI, company_id: int, **later: int) -> PastPrices | None:
    async with app.state.sessions() as session:
        return await price_history(session, company_id, datetime.now(UTC) + timedelta(**later))


async def test_what_it_says(app: FastAPI, client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    # From 163 up to 100, one less with each day.
    await store(app, same({d: str(100 + n) for n, d in enumerate(DAYS)}), company_id=company_id)
    await store(app, same(dict.fromkeys(DAYS, "50")), index_name="S&P 500")
    history = await history_of(app, company_id)
    assert history is not None
    assert history.published_at == NEW_YORK.closing(LAST_DAY)
    assert history.url == "https://eodhd.com/financial-summary/MSFT.US"
    lines = history.text.splitlines()
    assert "Change over the last 5 closes: Microsoft -4.8%, S&P 500 +0.0%" in lines
    assert "Change over the last 63 closes: Microsoft -38.7%, S&P 500 +0.0%" in lines
    assert lines[-65] == "Day | Microsoft | S&P 500"
    assert lines[-64] == f"{DAYS[-1]} | 163.0 | 100.0"
    assert lines[-1] == f"{LAST_DAY} | 100.0 | 100.0"


async def test_a_split_does_not_show_and_no_amount_of_money_either(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    old = {day: ("420", "210") for day in DAYS[3:]}
    await store(app, old | {day: ("210", "210") for day in DAYS[:3]}, company_id=company_id)
    history = await history_of(app, company_id)
    assert history is not None
    assert "Change over the last 5 closes: Microsoft +0.0%" in history.text
    assert "210" not in history.text and "420" not in history.text
    assert "S&P" not in history.text  # Nothing is stored of it.


async def test_a_dividend_shows_as_the_fall_that_a_question_counts(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    # 5 paid on the newest day. The source lowers the adjusted closes of all days before.
    before = {day: ("100", "95") for day in DAYS[1:]}
    await store(app, before | {LAST_DAY: ("95", "95")}, company_id=company_id)
    history = await history_of(app, company_id)
    assert history is not None
    assert "Change over the last 5 closes: Microsoft -5.0%" in history.text
    assert f"{DAYS[1]} | 105.3" in history.text
    assert "Dividends are not added back" in history.text


async def test_the_index_only_beside_the_same_days(app: FastAPI, client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    await store(app, same(dict.fromkeys(DAYS, "50")), company_id=company_id)
    await store(app, same(dict.fromkeys(DAYS[1:], "50")), index_name="S&P 500")
    history = await history_of(app, company_id)
    assert history is not None and "S&P" not in history.text


async def test_it_says_what_is_not_known_yet(app: FastAPI, client: AsyncClient) -> None:
    company_id = await add_microsoft(client, name="Micro | soft")
    await store(app, same(dict.fromkeys(DAYS[2:], "50")), company_id=company_id)
    history = await history_of(app, company_id)
    assert history is not None
    assert history.title.endswith(f"until {DAYS[2]}")
    assert "Trading days since then whose close is not known here: 2." in history.text
    assert "Day | Micro soft\n" in history.text


async def test_a_split_that_the_source_has_not_worked_in_yet(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    old = dict.fromkeys(DAYS[2:], "420")
    await store(app, same(old | dict.fromkeys(DAYS[:2], "210")), company_id=company_id)
    assert await history_of(app, company_id) is None


@pytest.mark.parametrize(
    ("missing", "there"),
    [(DAYS[10:13], True), (DAYS[10:14], False), (DAYS[:3], True), (DAYS[40:], False)],
)
async def test_gaps(app: FastAPI, client: AsyncClient, missing: list[date], there: bool) -> None:
    company_id = await add_microsoft(client)
    kept = [day for day in DAYS if day not in missing]
    await store(app, same(dict.fromkeys(kept, "50")), company_id=company_id)
    assert (await history_of(app, company_id) is not None) is there


async def test_old_prices_and_days_nobody_knows(app: FastAPI, client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    assert await history_of(app, company_id) is None
    await store(app, same(dict.fromkeys(DAYS, "50")), company_id=company_id)
    assert await history_of(app, company_id) is not None
    assert await history_of(app, company_id, days=14) is None
    assert await history_of(app, company_id, days=2000) is None  # After the calendar.


async def test_a_run_reads_it_beside_its_documents(
    app: FastAPI, client: AsyncClient, fake: ScriptedFake
) -> None:
    company_id = await add_microsoft(client)
    await store(app, same(every_day_one_percent(LAST_DAY, 420)), company_id=company_id)
    question = await ask_price(client, company_id, horizon="week")
    lineup_id = await add_lineup(client, *ALL_ROLES)
    run = await forecast_price(client, app, question["id"], lineup_id)
    title = f"Closing prices of Microsoft until {LAST_DAY}"
    assert [document["title"] for document in run["documents"]][1:] == [title]
    readers = [p for p in fake.prompts if f"Title: {title}\n" in p.user and "| 100.0" in p.user]
    assert len(readers) == 3  # The analysts. The others read what those found in it.
    assert all(re.search(r"standard deviation\): Microsoft 1\.0%", p.user) for p in readers)


async def test_a_run_on_stored_documents_reads_it_too(
    app: FastAPI, client: AsyncClient, fake: ScriptedFake
) -> None:
    company_id = await add_microsoft(client)
    await store(app, same(every_day_one_percent(LAST_DAY, 420)), company_id=company_id)
    news = Document(
        "a", Kind.NEWS, "Some news", "https://example.com/a", "Good.", datetime.now(UTC)
    )
    assert await store_document(app.state.sessions, company_id, "test", news)
    question = await ask_price(client, company_id, horizon="week")
    lineup_id = await add_lineup(client, *ALL_ROLES)
    path = f"/api/price-questions/{question['id']}"
    agents = [{"role": role, "model": "fake:steady"} for role in ALL_ROLES]
    cost = (await client.post(f"{path}/estimate", json={"agents": agents})).json()
    said = cost["estimate"]["assumptions"][0]
    assert said.endswith(
        "1 document with less than a page of text, and the past share prices of the company."
    )
    run = (await client.post(f"{path}/runs", json={"lineup_id": lineup_id})).json()
    titles = [document["title"] for document in run["documents"]]
    assert titles == ["Some news", f"Closing prices of Microsoft until {LAST_DAY}"]
    await app.state.runner.wait(run["id"])
    assert sum("standard deviation" in prompt.user for prompt in fake.prompts) == 3


class ByLength(PaidFake):
    """Costs something for each byte that an agent reads, and nothing for what it writes."""

    async def prices(self, model: str) -> Prices:
        rate = Rate(prompt=Decimal("0.00001"))
        return Prices(rate, rate)


@pytest.mark.parametrize("kind", ["named", "stored", "none", "question", "question without news"])
async def test_every_estimate_counts_it(settings: Settings, kind: str) -> None:
    app = create_app(settings, {"openrouter": ByLength()}, closes=closing_prices)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        await app.state.recorder.close()
        company_id = await add_microsoft(client)
        await store(app, same({LAST_DAY: "420"}), company_id=company_id)
        question = await ask_price(client, company_id, horizon="week")
        report = {
            "period": "2027-Q1",
            "report_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
            "eps_basis": "gaap",
            "currency": "USD",
        }
        added = await client.post(f"/api/companies/{company_id}/events", json=report)
        if kind in ("stored", "question"):
            news = Document(
                "a", Kind.NEWS, "News", "https://example.com/a", "Good.", datetime.now(UTC)
            )
            assert await store_document(app.state.sessions, company_id, "test", news)

        async def cost() -> tuple[Decimal, str]:
            agents = [{"role": "judge", "model": "openrouter:vendor/model"}]
            if kind.startswith("question"):
                path, body = f"price-questions/{question['id']}/estimate", {"agents": agents}
            else:
                draft = {
                    "event_id": added.json()["id"],
                    "lineup": {"name": "Draft", "agents": agents},
                }
                sizes = [{"text_bytes": 100, "title_bytes": 10}] if kind == "named" else []
                path, body = "chat", {"message": "", "draft": draft, "documents": sizes}
            answer = await client.post(f"/api/{path}", json=body)
            estimate = answer.json()["estimate"]
            return Decimal(estimate["estimated_usd"]), estimate["assumptions"][0]

        without, said = await cost()
        assert "past share prices of the company" not in said
        before = {d: c for d, c in every_day_one_percent(LAST_DAY, 420).items() if d != LAST_DAY}
        await store(app, same(before), company_id=company_id)
        history = await history_of(app, company_id)
        assert history
        much, said = await cost()
        assert said.endswith(", and the past share prices of the company.")
        tokens = len(history.text.encode()) // 4
        assert (much - without) / Decimal("0.00001") > tokens
