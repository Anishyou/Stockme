"""A made-up EODHD for the tests, and the samples in fixtures/eodhd.

Their form is that of real answers of 24 December 2026, got with EODHD's public key "demo".
The prices are real, but only a few days. Articles belong to their publishers, so titles,
texts and links are invented; dates, symbols, tags and all signs of formatting are real.
"""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text

from stockme.config import Settings
from stockme.main import create_app
from stockme.sources import EodhdNews, EodhdPrices, Http, Source
from stockme.sources import eodhd as module
from tests.helpers import ScriptedFake

KEY = "65f3a2b1c4d5e6f7.89012345"
SAMPLES = Path(__file__).parent / "fixtures" / "eodhd"


def sample(name: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = json.loads((SAMPLES / f"{name}.json").read_text())
    return items


def article(number: int = 1, *, days_ago: float = 1, **changes: Any) -> dict[str, Any]:
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(days=days_ago)
    return {
        **sample("news")[0],
        "date": at.isoformat(),
        "title": f"Story {number}",
        "content": f"What happened {number} times.",
        "link": f"https://news.example/{number}.html",
        **changes,
    }


def day(ago: int) -> date:
    """Two days ago at the latest, so that it is over everywhere, whatever the time is."""
    return datetime.now(UTC).date() - timedelta(days=ago)


def close(ago: int = 2, price: float = 100.5, **changes: Any) -> dict[str, Any]:
    return {
        **sample("prices")[0],
        "date": day(ago).isoformat(),
        "close": price,
        "adjusted_close": price,
        **changes,
    }


@dataclass
class Eodhd:
    news: list[Any] = field(default_factory=list)
    prices: list[Any] = field(default_factory=lambda: [close()])
    # By symbol, or for all under "".
    status: dict[str, int] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        symbol = symbol_in(request)
        status = self.status.get(symbol, self.status.get("", 200))
        if status != 200:
            return httpx.Response(status, text=f"Forbidden for {request.url}")
        answer = self.news if request.url.path == "/api/news" else self.prices
        return httpx.Response(200, text=json.dumps(answer))

    def asked(self, path: str) -> list[str]:
        """The symbols of all requests to /api/news or /api/eod so far."""
        found = [r for r in self.requests if r.url.path.startswith(path)]
        return [symbol_in(request) for request in found]


def symbol_in(request: httpx.Request) -> str:
    return request.url.params.get("s") or request.url.path.rsplit("/", 1)[-1]


@dataclass
class World:
    app: FastAPI
    client: AsyncClient
    eodhd: Eodhd

    async def add(self, ticker: str, country: str = "DE", report_in: float | None = None) -> int:
        body = {"name": f"{ticker} AG", "ticker": ticker, "country": country}
        response = await self.client.post("/api/companies", json=body)
        assert response.status_code == 201, response.text
        company_id: int = response.json()["id"]
        if report_in is not None:
            await self.add_report(company_id, report_in)
        return company_id

    async def add_report(self, company_id: int, days: float) -> int:
        body = {
            "period": "2027-Q1",
            "report_at": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
            "eps_estimate": "1.45",
            "eps_basis": "ifrs",
            "currency": "EUR",
        }
        response = await self.client.post(f"/api/companies/{company_id}/events", json=body)
        assert response.status_code == 201, response.text
        event_id: int = response.json()["id"]
        return event_id

    async def collect(self, company_id: int = 1) -> dict[str, Any]:
        """By source: the number of new things, or the error."""
        response = await self.client.post(f"/api/companies/{company_id}/collect")
        assert response.status_code == 200, response.text
        return {
            o["source"]: o["new"] if o["error"] is None else o["error"] for o in response.json()
        }

    async def catch_up(self) -> None:
        """What the daily collection does every hour."""
        collector = self.app.state.collector
        for source in collector.sources:
            await collector._catch_up(source)

    async def sources(self) -> dict[str, Any]:
        return {s["name"]: s for s in (await self.client.get("/api/sources")).json()}

    async def rows(self, statement: str) -> list[Any]:
        async with self.app.state.sessions() as session:
            return list(await session.execute(text(statement)))

    async def change(self, statement: str) -> None:
        async with self.app.state.sessions.begin() as session:
            await session.execute(text(statement))

    async def next_day(self) -> None:
        await self.change(
            "UPDATE counted_requests SET day = day - 1, asked_at = asked_at - interval '1 day'"
        )
        await self.change("DELETE FROM collected_days")  # Only the current day matters.


Enter = Callable[..., Any]


@pytest.fixture
def enter(settings: Settings, fake: ScriptedFake, monkeypatch: pytest.MonkeyPatch) -> Enter:
    monkeypatch.setattr(module, "PAUSE", 0.0)

    @asynccontextmanager
    async def world(
        *kinds: type[Source], eodhd: Eodhd | None = None, **changes: Any
    ) -> AsyncIterator[World]:
        eodhd = eodhd or Eodhd()
        changed = settings.model_copy(update={"eodhd_api_key": SecretStr(KEY), **changes})
        http = Http(httpx.MockTransport(eodhd.answer), pauses=(0.0, 0.0))
        app = create_app(changed, {"fake": fake}, http, kinds or (EodhdNews, EodhdPrices))
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
        ):
            yield World(app, client, eodhd)

    return world
