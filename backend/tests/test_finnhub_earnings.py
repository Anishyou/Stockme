"""The earnings calendar of Finnhub.

No real answer has been seen yet, because there was no key when this was built. The
samples are written by hand from Finnhub's public documentation
(https://finnhub.io/docs/api/earnings-calendar and https://finnhub.io/static/swagger.json,
read on 24 December 2026). Compare them with a real answer as soon as there is a key.
"""

import asyncio
import json
import logging
import random
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from stockme.config import Settings
from stockme.db import ROW_NEVER_CHANGES, error_code
from stockme.main import create_app
from stockme.models import Company, Country
from stockme.sources import (
    SOURCES,
    Collector,
    FinnhubEarnings,
    Http,
    SourceError,
    finnhub_earnings,
    finnhub_news,
    usable_sources,
)
from stockme.sources.finnhub_earnings import Entry, _due, choose, read_answer, report_time
from tests.helpers import ScriptedFake, add_lineup, document, report_is_out, start_run

KEY = "very-secret"
TODAY = datetime.now(UTC).date()

# The sample answer of the documentation, word for word. Apple's fiscal year begins in
# October, so "quarter 1 of 2020", reported in January 2020, is its fiscal quarter.
DOCUMENTED = json.loads("""
{
  "earningsCalendar": [
    {
      "date": "2020-01-28",
      "epsActual": 4.99,
      "epsEstimate": 4.5474,
      "hour": "amc",
      "quarter": 1,
      "revenueActual": 91819000000,
      "revenueEstimate": 88496400810,
      "symbol": "AAPL",
      "year": 2020
    },
    {
      "date": "2019-10-30",
      "epsActual": 3.03,
      "epsEstimate": 2.8393,
      "hour": "amc",
      "quarter": 4,
      "revenueActual": 64040000000,
      "revenueEstimate": 62985161760,
      "symbol": "AAPL",
      "year": 2019
    }
   ]
}
""")


def entry(days: int = 30, **changes: Any) -> dict[str, Any]:
    """A report that is still to come, in the form of the documented sample."""
    day = TODAY + timedelta(days=days)
    return {
        "date": day.isoformat(),
        "epsActual": None,
        "epsEstimate": 1.4512,
        "hour": "amc",
        "quarter": 1,
        "revenueActual": None,
        "revenueEstimate": 88496400810,
        "symbol": "TST",
        # The same for every entry, so that nothing here depends on the turn of the year.
        "year": TODAY.year,
        **changes,
    }


def period(item: dict[str, Any]) -> str:
    return f"{item['year']}-Q{item['quarter']}"


def due(item: dict[str, Any], country: Country = Country.US) -> datetime:
    return report_time(country, date.fromisoformat(item["date"]), item["hour"])


@dataclass
class World:
    app: FastAPI
    client: AsyncClient
    items: list[Any]
    requests: list[httpx.Request]
    status: int = 200
    body: Any = None  # In place of the items.

    async def collect(self) -> dict[str, Any]:
        response = await self.client.post("/api/companies/1/collect")
        assert response.status_code == 200, response.text
        outcome: dict[str, Any]
        (outcome,) = response.json()
        return outcome

    async def collected(self, *items: Any) -> int:
        """How many snapshots were new when the calendar holds just these entries."""
        self.items[:] = items
        outcome = await self.collect()
        assert outcome["error"] is None, outcome
        new: int = outcome["new"]
        return new

    async def events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = (await self.client.get("/api/events")).json()
        return events

    async def event(self) -> tuple[datetime, str | None]:
        """Time and estimate of the only event."""
        (event,) = await self.events()
        return datetime.fromisoformat(event["report_at"]), event["eps_estimate"]

    async def add_event(self, item: dict[str, Any], **changes: Any) -> int:
        """Entered by the owner."""
        body = {
            "period": period(item),
            "report_at": due(item).isoformat(),
            "eps_basis": "adjusted",
            "currency": "USD",
            **changes,
        }
        response = await self.client.post("/api/companies/1/events", json=body)
        assert response.status_code == 201, response.text
        event_id: int = response.json()["id"]
        return event_id

    async def patch(self, event_id: int = 1, **changes: Any) -> None:
        response = await self.client.patch(f"/api/events/{event_id}", json=changes)
        assert response.status_code == 200, response.text

    async def start(self) -> httpx.Response:
        """Asks for a run on the first event."""
        lineup_id = await add_lineup(self.client, "judge")
        body = {"lineup_id": lineup_id, "documents": [document()]}
        return await self.client.post("/api/events/1/runs", json=body)

    async def lock(self) -> int:
        """Leaves the first event with locked forecasts."""
        response = await self.start()
        assert response.status_code == 202, response.text
        run_id: int = response.json()["id"]
        await self.app.state.runner.wait(run_id)
        return run_id

    async def in_time(self, run_id: int) -> set[bool]:
        run = (await self.client.get(f"/api/runs/{run_id}")).json()
        assert len(run["forecasts"]) == 2, run
        return {forecast["locked_in_time"] for forecast in run["forecasts"]}

    async def rows(self, statement: str) -> list[Any]:
        async with self.app.state.sessions() as session:
            return list(await session.execute(text(statement)))

    async def execute(self, *statements: str) -> None:
        async with self.app.state.sessions.begin() as session:
            for statement in statements:
                await session.execute(text(statement))


Enter = Callable[..., Any]


@pytest.fixture
def enter(settings: Settings, fake: ScriptedFake, monkeypatch: pytest.MonkeyPatch) -> Enter:
    monkeypatch.setattr(finnhub_earnings, "PAUSE", 0.0)

    @asynccontextmanager
    async def world(country: str = "US", **changes: Any) -> AsyncIterator[World]:
        items: list[Any] = []
        requests: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            body = {"earningsCalendar": items} if it.body is None else it.body
            return httpx.Response(it.status, text=json.dumps(body))

        changed = settings.model_copy(update={"finnhub_api_key": SecretStr(KEY), **changes})
        http = Http(httpx.MockTransport(answer), pauses=(0.0, 0.0))
        app = create_app(changed, {"fake": fake}, http, [FinnhubEarnings])
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
        ):
            it = World(app, client, items, requests)
            company = {"name": "Test", "ticker": "TST", "country": country}
            await client.post("/api/companies", json=company)
            yield it

    return world


# From a report in the calendar to an event


async def test_a_new_report_becomes_an_event(enter: Enter) -> None:
    async with enter() as world:
        item = entry()
        assert await world.collected(item) == 1
        (event,) = await world.events()
        assert event["period"] == period(item)
        assert datetime.fromisoformat(event["report_at"]) == due(item)
        assert (event["eps_estimate"], event["eps_basis"], event["currency"]) == (
            "1.4512",
            "adjusted",
            "USD",
        )
        (request,) = world.requests
        assert request.url.host == "finnhub.io"
        assert request.url.path == "/api/v1/calendar/earnings"
        assert request.headers["x-finnhub-token"] == KEY
        assert KEY not in str(request.url)
        assert dict(request.url.params) == {
            "from": (TODAY - timedelta(days=28)).isoformat(),
            "to": (TODAY + timedelta(days=100)).isoformat(),
            "symbol": "TST",
        }


async def test_a_german_company_is_asked_for_at_xetra(enter: Enter) -> None:
    async with enter("DE") as world:
        item = entry(symbol="TST.DE")  # Its hour counts for nothing yet.
        assert await world.collected(item) == 1
        assert world.requests[0].url.params["symbol"] == "TST.DE"
        assert world.requests[0].url.params["international"] == "true"
        (event,) = await world.events()
        assert datetime.fromisoformat(event["report_at"]) == due(item, Country.DE)
        assert (event["eps_basis"], event["currency"]) == ("adjusted", "EUR")


async def test_an_answer_about_another_company_is_ignored(enter: Enter) -> None:
    async with enter("DE") as world:
        # The American company with the same ticker, and the same share elsewhere.
        assert await world.collected(entry(), entry(symbol="TST.F")) == 0
        assert await world.events() == []
        assert await world.rows("SELECT FROM estimate_snapshots") == []


async def test_nothing_new_changes_nothing(enter: Enter) -> None:
    async with enter() as world:
        item = entry(epsEstimate=1.23456789)
        rows = "SELECT xmin::text, * FROM earnings_events"
        assert await world.collected(item) == 1
        before = await world.rows(rows)
        assert await world.collected(item) == 0
        assert await world.rows(rows) == before
        assert (await world.event())[1] == "1.2346"


async def test_two_reports_ahead_are_two_events(enter: Enter) -> None:
    async with enter() as world:
        assert await world.collected(entry(95, quarter=2), entry(4)) == 2
        assert [event["period"][-2:] for event in await world.events()] == ["Q1", "Q2"]


async def test_an_event_follows_the_calendar(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        # The fiscal quarter names the event, so it may move across a calendar quarter.
        for days, estimate in ((95, 1.5), (3, 1.6)):
            moved = entry(days, epsEstimate=estimate)
            await world.collected(moved)
            assert await world.event() == (due(moved), f"{estimate}000")


async def test_what_the_calendar_leaves_out(enter: Enter) -> None:
    async with enter() as world:
        first = entry()
        await world.collected(first)
        # An estimate that is missing today is no new one.
        await world.collected(entry(epsEstimate=None))
        assert await world.event() == (due(first), "1.4512")
        # Without an hour, the report could come at any time of the day.
        await world.collected(entry(hour=""))
        assert await world.event() == (due(entry(hour=None)), "1.4512")
        # A report that is gone may be back tomorrow, so its event stays.
        assert await world.collected() == 0
        assert await world.event() == (due(entry(hour=None)), "1.4512")


@pytest.mark.parametrize("actual", [None, 1.5])
async def test_a_report_in_the_past_is_only_kept(enter: Enter, actual: float | None) -> None:
    async with enter() as world:
        assert await world.collected(entry(-3, epsActual=actual)) == 1
        assert await world.events() == []


async def test_a_result_before_its_date_makes_no_event(enter: Enter) -> None:
    async with enter() as world:
        assert await world.collected(entry(5, epsActual=1.5)) == 1
        assert await world.events() == []
        await world.collected(entry(5))
        before = await world.event()
        await world.collected(entry(9, epsActual=1.5, epsEstimate=2))
        assert await world.event() == before


async def test_a_report_that_came_early_ends_its_event(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        early = entry(-1, epsActual=1.5, epsEstimate=1.4)
        await world.collected(early)
        # Only the time: the estimate that the event had before the report stays.
        assert await world.event() == (due(early), "1.4512")
        # And from then on nothing changes any more.
        await world.collected(entry(5, epsEstimate=9))
        assert await world.event() == (due(early), "1.4512")


async def test_a_reported_eps_is_no_result(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        await world.collected(entry(-1, epsActual=1.5))
        assert await world.rows("SELECT FROM results") == []


async def test_another_name_for_the_same_report_makes_no_second_event(enter: Enter) -> None:
    async with enter() as world:
        item = entry(30)
        await world.add_event(item, period=f"{item['year']}-Q3")
        assert await world.collected(item) == 1  # The snapshot is kept in any case.
        assert len(await world.events()) == 1
        await world.collected(item, entry(80, quarter=2))
        assert len(await world.events()) == 2


async def test_one_report_under_two_names_makes_one_event(enter: Enter) -> None:
    async with enter() as world:
        assert await world.collected(entry(30), entry(32, quarter=2)) == 2
        assert (await world.event())[0] == due(entry(30))


# When Finnhub renames its quarters

RENAMED = {"quarter": 4}


async def test_an_event_stays_with_its_report_when_quarters_are_renamed(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5), entry(95, quarter=2, epsEstimate=9))
        run_id = await world.lock()
        before = await world.events()
        for _ in range(2):
            renamed = entry(5, **RENAMED), entry(95, epsEstimate=9)
            await world.collected(*renamed)
            assert await world.events() == before
        assert await world.in_time(run_id) == {True}
        # It does not stay open longer than its report, nor does the other one.
        await world.collected(entry(3, **RENAMED), entry(94))
        times = [datetime.fromisoformat(event["report_at"]) for event in await world.events()]
        assert times == [due(entry(3)), due(entry(94))]
        # But a later date under another name is left alone.
        await world.collected(entry(9, **RENAMED), entry(94))
        times = [datetime.fromisoformat(event["report_at"]) for event in await world.events()]
        assert times == [due(entry(3)), due(entry(94))]


async def test_a_new_name_is_no_new_date(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        before = await world.event()
        # What the event was called is now the report after it, which has no event yet.
        await world.collected(entry(5, **RENAMED), entry(95, epsEstimate=9))
        assert await world.event() == before


async def test_an_event_does_not_move_to_a_report_that_has_one(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5), entry(95, quarter=2))
        before = await world.events()
        # Renamed, and the report that the event stands for is missing today.
        for item in (entry(95), entry(5, quarter=2)):
            await world.collected(item)
            assert await world.events() == before


@pytest.mark.parametrize("actual", [None, 2])
async def test_a_renamed_report_that_is_past_closes_its_event(
    enter: Enter, actual: int | None
) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        out = entry(-1, epsActual=actual, **RENAMED)
        await world.collected(out)
        assert await world.event() == (due(out), "1.4512")
        assert (await world.start()).status_code == 409


@pytest.mark.parametrize("known", [False, True])
async def test_an_old_event_does_not_take_over_a_new_name(enter: Enter, known: bool) -> None:
    async with enter() as world:
        # Last quarter's report, and the next one under the name that it had.
        if known:
            await world.collected(entry(5, quarter=2))
        await world.execute(
            "INSERT INTO earnings_events (company_id, period, report_at, eps_basis, currency, "
            f"report_at_follows_source) VALUES (1, '{period(entry())}', "
            "now() - interval '85 days', 'adjusted', 'USD', true)"
        )
        await world.collected(entry(3))
        old, *event = [datetime.fromisoformat(e["report_at"]) for e in await world.events()]
        assert old < datetime.now(UTC) - timedelta(days=80)
        assert event == ([due(entry(3))] if known else [])


async def test_an_event_with_a_forecast_never_moves_to_the_next_report(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        run_id = await world.lock()
        before = await world.event()
        unreadable = entry(-1, epsActual="n/a", **RENAMED)
        for answer in ([entry(95)], [unreadable, entry(95)], [entry(-1), entry(95)]):
            caplog.clear()
            await world.collected(*answer)
            assert await world.event() == before
            assert "Event 1: the source has nothing near its time" in caplog.text
        # A new date that can be this report, and one that is earlier, are followed.
        for days in (25, 2):
            await world.collected(entry(days))
            assert (await world.event())[0] == due(entry(days))
        assert await world.in_time(run_id) == {True}


async def test_an_event_that_nobody_used_moves_any_distance(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(5))
        await world.collected(entry(95, epsEstimate=2))
        assert await world.event() == (due(entry(95)), "2.0000")


async def test_an_open_event_without_its_report_is_logged_each_time(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        for item in (entry(5, **RENAMED), entry(-1, epsActual=2, **RENAMED)):
            caplog.clear()
            await world.collected(item)
            assert "Event 1: the source has nothing near its time" in caplog.text
        assert len(await world.events()) == 2


async def test_an_event_beyond_the_calendar_is_not_logged(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.add_event(entry(150))
        await world.collected()
        assert "near its time" not in caplog.text
        # But it is if its report comes much earlier.
        await world.patch(report_at=due(entry(140)).isoformat())
        await world.collected(entry(60))
        assert "Event 1: the source has nothing near its time" in caplog.text


async def test_two_periods_near_an_event_are_logged(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        assert "near its time" not in caplog.text
        await world.collected(entry(30, **RENAMED), entry(40))
        assert (await world.event())[0] == due(entry(40))
        assert f"near its time, which is now {due(entry(40))}" in caplog.text


async def test_only_the_owner_opens_a_passed_event_again(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.collected(entry(1))
        await report_is_out(world.app, 1)
        before = await world.event()
        await world.collected(entry(9, epsEstimate=1.6))
        assert await world.event() == before
        assert "Event 1: passed, but the source now says" in caplog.text
        await world.patch(report_at=due(entry(9)).isoformat())
        await world.collected(entry(9, epsEstimate=1.6))
        assert await world.event() == (due(entry(9)), "1.6000")
        assert (await world.start()).status_code == 202


@pytest.mark.parametrize("seed", range(4))
async def test_random_answers_over_half_a_year(
    enter: Enter, caplog: pytest.LogCaptureFixture, seed: int
) -> None:
    """Reports come nearer, move, go missing and get other names. Whatever happens, a forecast
    stays with its report, and an event that is open after it is named in the log."""
    rng = random.Random(seed)  # noqa: S311
    reports = [rng.randint(5, 40) + 91 * number for number in range(3)]  # Days from now.
    renamed = 0
    about: dict[int, int] = {}  # Which report an event with a forecast is about.
    async with enter() as world:
        await world.execute(
            "ALTER TABLE estimate_snapshots DISABLE TRIGGER estimate_snapshots_never_change"
        )
        for _ in range(20):
            # Time passes: instead of the clock, everything else moves.
            days = rng.randint(1, 12)
            await world.execute(
                "DELETE FROM estimate_snapshots",
                "ALTER TABLE earnings_events DISABLE TRIGGER earnings_events_protect",
                f"UPDATE earnings_events SET report_at = report_at - interval '{days} days'",
                "ALTER TABLE earnings_events ENABLE ALWAYS TRIGGER earnings_events_protect",
            )
            reports = [day - days + (rng.randint(-4, 4) if day > 20 else 0) for day in reports]
            renamed = rng.choice([renamed, renamed, 0, 1])
            listed = {
                number: entry(day, quarter=number + 1 + renamed, epsActual=1 if day < 0 else None)
                for number, day in enumerate(reports)
                if -28 <= day <= 100 and rng.random() > 0.15
            }
            caplog.clear()
            await world.collected(*listed.values())

            now = datetime.now(UTC)
            for event in await world.events():
                at = datetime.fromisoformat(event["report_at"])
                nearest = min(range(3), key=lambda n: abs(reports[n] - (at - now).days))
                assert about.get(event["id"], nearest) == nearest
                if at > now and event["id"] not in about:
                    await start_run(world.client, event["id"], "judge")
                    about[event["id"]] = nearest
                if at > now and nearest in listed and reports[nearest] < 0:
                    assert f"Event {event['id']}:" in caplog.text
    assert len(about) >= 2


# What the owner entered


async def test_what_the_owner_entered_stays(enter: Enter) -> None:
    async with enter() as world:
        own = entry(30)
        await world.add_event(own, eps_estimate="2")
        await world.collected(entry(33))
        assert await world.event() == (due(own), "2.0000")


async def test_the_time_of_the_owner_stays_when_quarters_are_renamed(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.add_event(entry(5))
        for days in (2, -1):
            caplog.clear()
            await world.collected(entry(days, **RENAMED))
            assert await world.event() == (due(entry(5)), None)
            assert "Event 1: the source has an earlier report time" in caplog.text


async def test_an_estimate_that_was_not_entered_is_filled_in(enter: Enter) -> None:
    async with enter() as world:
        own = entry(30)
        await world.add_event(own)
        await world.collected(entry(33))
        assert await world.event() == (due(own), "1.4512")
        await world.collected(entry(33, epsEstimate=1.5))
        assert await world.event() == (due(own), "1.5000")


@pytest.mark.parametrize("other", [{"eps_basis": "gaap"}, {"currency": "EUR"}])
async def test_an_estimate_that_does_not_fit_is_not_filled_in(
    enter: Enter, other: dict[str, str]
) -> None:
    async with enter() as world:
        await world.add_event(entry(), **other)
        await world.collected(entry())
        assert (await world.event())[1] is None


async def test_a_period_that_means_another_report_is_not_filled_in(enter: Enter) -> None:
    # The owner counts calendar quarters, the source the company's own.
    async with enter() as world:
        own = entry(95)
        await world.add_event(own)
        await world.collected(entry(4))
        assert await world.event() == (due(own), None)


async def test_a_change_by_hand_counts_for_its_field_only(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        await world.patch(eps_estimate="3")
        moved = entry(31, epsEstimate=1.6)
        await world.collected(moved)
        assert await world.event() == (due(moved), "3.0000")

        own = datetime.now(UTC).replace(microsecond=0) + timedelta(days=29)
        await world.patch(report_at=own.isoformat())
        await world.collected(entry(32, epsEstimate=1.7))
        assert await world.event() == (own, "3.0000")


async def test_an_estimate_removed_by_hand_stays_away(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry())
        await world.patch(eps_estimate=None)
        await world.collected(entry(epsEstimate=1.6))
        assert (await world.event())[1] is None


async def test_the_same_value_sent_again_is_no_change(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        (before,) = await world.events()
        assert before["report_at_follows_source"] and before["eps_estimate_follows_source"]
        # A form that sends everything, although only the estimate is new.
        await world.patch(eps_estimate="3", report_at=before["report_at"])
        (after,) = await world.events()
        assert after["report_at_follows_source"] and not after["eps_estimate_follows_source"]
        await world.collected(entry(3))
        assert await world.event() == (due(entry(3)), "3.0000")


async def test_a_basis_changed_by_the_owner_stays(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry())
        await world.patch(eps_basis="gaap")
        # The estimate was for the other basis.
        for _ in range(2):
            (event,) = await world.events()
            assert (event["eps_basis"], event["eps_estimate"]) == ("gaap", None)
            await world.collected(entry(epsEstimate=1.6))
        await world.patch(eps_basis="adjusted")
        await world.collected(entry(epsEstimate=1.7))
        assert (await world.event())[1] == "1.7000"
        # An estimate sent along is for the new basis, also if the number is the same.
        await world.patch(eps_basis="gaap", eps_estimate="1.7")
        await world.patch(eps_basis="adjusted")
        await world.collected(entry(epsEstimate=1.8))
        assert (await world.event())[1] == "1.7000"


@pytest.mark.parametrize(("seconds", "estimate"), [(0, "1.4512"), (1, None)])
async def test_where_the_same_report_ends(enter: Enter, seconds: int, estimate: str | None) -> None:
    async with enter() as world:
        own = due(entry(30)) + timedelta(days=21, seconds=seconds)
        await world.add_event(entry(30), report_at=own.isoformat())
        await world.collected(entry(30))
        assert await world.event() == (own, estimate)


async def test_a_report_that_is_out_cannot_be_forecast(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        own = await world.add_event(entry(5), eps_estimate="2")
        await world.collected(entry(-1))
        assert f"Event {own}: the source has an earlier report time" in caplog.text
        assert (await world.start()).status_code == 202  # Nothing was reported yet.
        await world.collected(entry(-1, epsActual=1.5))
        refused = await world.start()
        assert refused.status_code == 409
        for part in ("finnhub-earnings", entry(-1)["date"], "1.5", f"PATCH /api/events/{own}"):
            assert part in refused.json()["detail"]
        assert await world.event() == (due(entry(5)), "2.0000")
        # The chat says the same beforehand.
        drafted = (await world.client.post("/api/chat", json={"message": "research TST"})).json()
        assert drafted["draft"]["event_id"] == own
        assert drafted["reason"] == f"This cannot start. {refused.json()['detail']}."
        assert drafted["blocked_by"] == "reported"

        # If it was another report, a report time further away from it is the way out.
        away = datetime.now(UTC) + timedelta(days=21)
        await world.patch(report_at=away.isoformat())
        assert (await world.start()).status_code == 202
        await world.patch(report_at=due(entry(5)).isoformat())
        assert (await world.start()).status_code == 409

        # Only what the source said last counts, and not a report in the future.
        await world.collected(entry(2, epsActual=1.5))
        assert (await world.start()).status_code == 202


async def test_a_change_by_hand_during_a_collection_stays(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(10))
        async with world.app.state.sessions.begin() as owner:
            await owner.execute(
                text(
                    "UPDATE earnings_events "
                    "SET eps_estimate = 7, eps_estimate_follows_source = false"
                )
            )
            collection = asyncio.create_task(world.collected(entry(12, epsEstimate=3)))
            await asyncio.sleep(0.3)
            assert not collection.done()
        await collection
        assert await world.event() == (due(entry(12)), "7.0000")


async def test_an_event_added_by_hand_during_a_collection_stays(enter: Enter) -> None:
    async with enter() as world:
        async with world.app.state.sessions.begin() as owner:
            await owner.execute(
                text(
                    "INSERT INTO earnings_events "
                    "(company_id, period, report_at, eps_estimate, eps_basis, currency) "
                    "VALUES (1, :period, now() + interval '10 days', 7, 'adjusted', 'USD')"
                ),
                {"period": period(entry())},
            )
            collection = asyncio.create_task(world.collected(entry(10)))
            await asyncio.sleep(0.3)
            assert not collection.done()
        assert await collection == 1
        assert (await world.event())[1] == "7.0000"


async def test_a_change_by_hand_wins_over_one_by_the_source_at_that_moment(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry())
        async with world.app.state.sessions.begin() as source:
            await source.execute(text("UPDATE earnings_events SET eps_estimate = 9"))
            patch = asyncio.create_task(world.patch(eps_estimate="1.4512"))
            await asyncio.sleep(0.2)
            assert not patch.done()
        await patch
        assert (await world.event())[1] == "1.4512"


# Events that agents have worked on


async def test_an_estimate_revised_after_the_lock(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry(30))
        run = await start_run(world.client, 1, "judge")
        await world.app.state.runner.wait(run["id"])
        await world.collected(entry(31, epsEstimate=1.6))
        assert (await world.event())[1] == "1.6000"
        shown = (await world.client.get(f"/api/runs/{run['id']}")).json()
        forecast = next(f for f in shown["forecasts"] if f["question"] == "eps_beat")
        assert forecast["eps_estimate"] == "1.4512"
        assert datetime.fromisoformat(forecast["report_at"]) == due(entry(30))
        assert forecast["locked_in_time"] is True

        # The report was yesterday, so this forecast came too late.
        await world.collected(entry(-1, epsActual=2))
        shown = (await world.client.get(f"/api/runs/{run['id']}")).json()
        assert {f["locked_in_time"] for f in shown["forecasts"]} == {False}


async def test_nothing_changes_after_the_report_time(
    enter: Enter, caplog: pytest.LogCaptureFixture
) -> None:
    async with enter() as world:
        await world.collected(entry(1))
        run = await start_run(world.client, 1, "judge")
        await world.app.state.runner.wait(run["id"])
        await report_is_out(world.app, 1)
        before = await world.event()
        # Corrected and postponed. The day is still kept, and the log says what was not done.
        for days in (-2, 9):
            caplog.clear()
            assert await world.collected(entry(days, epsEstimate=9)) == 1
            assert await world.event() == before
            assert "Event 1: passed, but the source now says" in caplog.text


async def test_estimates_are_no_documents(enter: Enter) -> None:
    async with enter() as world:
        await world.collected(entry())
        lineup = {"name": "Test", "agents": [{"role": "judge", "model": "fake:steady"}]}
        await world.client.post("/api/lineups", json=lineup)
        refused = await world.client.post("/api/events/1/runs", json={"lineup_id": 1})
        assert refused.status_code == 409


# Snapshots

SNAPSHOTS = "SELECT * FROM estimate_snapshots ORDER BY id"


async def test_each_day_is_kept_as_it_was(enter: Enter) -> None:
    async with enter() as world:
        item = entry(epsEstimate=1.23456789, revenueEstimate=1.5e17)
        assert await world.collected(item) == 1
        # The next day: the same row again, although nothing changed.
        await world.execute(
            "ALTER TABLE estimate_snapshots DISABLE TRIGGER estimate_snapshots_never_change",
            "UPDATE estimate_snapshots SET day = day - 1",
            "ALTER TABLE estimate_snapshots ENABLE ALWAYS TRIGGER estimate_snapshots_never_change",
        )
        assert await world.collected(item) == 1
        # A change within the day is kept beside the first, and so is the way back.
        assert await world.collected({**item, "epsActual": -0.5}) == 1
        assert await world.collected(item) == 1
        assert await world.collected(item) == 0

        rows = await world.rows(SNAPSHOTS)
        yesterday = TODAY - timedelta(days=1)
        assert [(row.day, row.number) for row in rows] == [
            (yesterday, 1),
            (TODAY, 1),
            (TODAY, 2),
            (TODAY, 3),
        ]
        assert [row.eps_actual for row in rows] == [None, None, Decimal("-0.5"), None]
        assert rows[0].source == "finnhub-earnings"
        assert rows[0].period == period(item)
        assert rows[0].report_date.isoformat() == item["date"]
        assert rows[0].hour == "amc"
        assert rows[0].eps_estimate == Decimal("1.23456789")
        assert rows[0].revenue_estimate == 150_000_000_000_000_000

        shown = (await world.client.get("/api/companies/1/estimates")).json()
        assert [(s["day"], s["number"]) for s in shown] == [
            (row.day.isoformat(), row.number) for row in reversed(rows)
        ]
        assert shown[0]["eps_estimate"] == "1.23456789"
        assert shown[0]["revenue_estimate"] == "150000000000000000"
        page = await world.client.get("/api/companies/1/estimates", params={"limit": 1})
        assert page.json() == shown[:1]
        assert (await world.client.get("/api/companies/9/estimates")).status_code == 404


@pytest.mark.parametrize("replica", [False, True])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE estimate_snapshots SET eps_estimate = 9",
        "DELETE FROM estimate_snapshots",
        "TRUNCATE estimate_snapshots",
        "TRUNCATE companies CASCADE",
    ],
)
async def test_snapshots_never_change(enter: Enter, statement: str, replica: bool) -> None:
    async with enter() as world:
        await world.collected(entry())
        async with world.app.state.sessions() as session:
            if replica:
                await session.execute(text("SET session_replication_role = replica"))
            with pytest.raises(DBAPIError) as caught:
                await session.execute(text(statement))
            assert error_code(caught.value) == ROW_NEVER_CHANGES


INSERT = (
    "INSERT INTO estimate_snapshots (company_id, source, period, report_date, day, number, "
    "taken_at, {column}) VALUES (1, 'x', '2027-Q1', now(), '2020-01-01', 7, '2020-01-01', {value})"
)


async def test_the_database_dates_and_numbers_a_snapshot(enter: Enter) -> None:
    async with enter() as world:
        await world.execute(*[INSERT.format(column="hour", value="NULL")] * 2)
        rows = await world.rows(SNAPSHOTS)
        assert [(row.day, row.number) for row in rows] == [(TODAY, 1), (TODAY, 2)]
        assert rows[0].taken_at.date() == TODAY


@pytest.mark.parametrize(
    "column", ["eps_estimate", "eps_actual", "revenue_estimate", "revenue_actual"]
)
@pytest.mark.parametrize("value", ["'NaN'", "'Infinity'", "'-Infinity'"])
async def test_a_snapshot_holds_only_numbers(enter: Enter, column: str, value: str) -> None:
    async with enter() as world:
        with pytest.raises(DBAPIError) as caught:
            await world.execute(INSERT.format(column=column, value=value))
        assert error_code(caught.value) == "23514"


# Answers that make no sense


def test_the_documented_answer_is_understood() -> None:
    first, second = read_answer(DOCUMENTED, "AAPL")
    assert first == Entry(
        period="2020-Q1",
        report_date=date(2020, 1, 28),
        hour="amc",
        eps_estimate=Decimal("4.5474"),
        eps_actual=Decimal("4.99"),
        revenue_estimate=Decimal(88496400810),
        revenue_actual=Decimal(91819000000),
    )
    assert second.period == "2019-Q4"


@pytest.mark.parametrize(
    "body", [[], {}, "x", 1, {"earningsCalendar": None}, {"earningsCalendar": {}}, {"error": KEY}]
)
async def test_an_answer_of_another_shape_is_an_error(enter: Enter, body: Any) -> None:
    async with enter() as world:
        world.body = body
        outcome = await world.collect()
        assert outcome["error"] == "finnhub.io sent an answer without an earnings calendar"
        # So it is tried again today.
        assert await world.rows("SELECT FROM collected_days") == []


@pytest.mark.parametrize(
    "bad",
    [
        {"date": None},
        {"date": ""},
        {"date": 20270128},
        {"date": "2027-02-30"},
        {"date": "20270128"},
        {"date": "2027-01-28T00:00:00"},
        {"year": None},
        {"year": "2027"},
        {"year": 2027.0},
        {"year": 0},
        {"year": TODAY.year + 3},
        {"quarter": None},
        {"quarter": 0},
        {"quarter": 5},
        {"quarter": True},
        {"hour": 16},
        {"epsEstimate": "1.45"},
        {"epsEstimate": True},
        {"epsEstimate": [1.45]},
        {"epsEstimate": float("nan")},
        {"epsEstimate": float("-inf")},
        {"epsEstimate": 1e9},
        {"epsActual": "n/a"},
        {"revenueEstimate": 10**30},
        {"revenueActual": {}},
        {"symbol": None},
        {"symbol": 7},
    ],
)
def test_an_entry_that_cannot_be_understood_is_left_out(bad: dict[str, Any]) -> None:
    good = entry(quarter=2)
    (read,) = read_answer({"earningsCalendar": [entry(**bad), "x", None, good]}, "TST")
    assert read.period == period(good)
    with pytest.raises(SourceError, match="cannot be understood"):
        read_answer({"earningsCalendar": [entry(**bad)]}, "TST")


def test_values_that_are_missing_are_no_problem() -> None:
    required = {key: entry()[key] for key in ("symbol", "date", "year", "quarter")}
    (read,) = read_answer({"earningsCalendar": [required]}, "TST")
    assert (read.hour, read.eps_estimate, read.eps_actual) == (None, None, None)


async def test_entries_outside_the_time_asked_for_are_ignored(enter: Enter) -> None:
    async with enter() as world:
        assert await world.collected(entry(-29), entry(101, quarter=2)) == 0


async def test_errors_and_logs_keep_the_key(enter: Enter, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        async with enter() as world:
            world.status, world.body = 401, {"error": KEY}
            outcome = await world.collect()
    assert outcome["error"] == "finnhub.io refused the key (status 401)"
    assert KEY not in caplog.text


# One entry out of several


def test_the_order_of_the_entries_does_not_matter() -> None:
    now = datetime(2027, 1, 20, 12, tzinfo=UTC)

    def made(
        day: int, eps: str | None = "1", actual: str | None = None, hour: Any = "amc"
    ) -> Entry:
        e, a = (None if value is None else Decimal(value) for value in (eps, actual))
        return Entry("2027-Q1", date(2027, 1, day), hour, e, a, None, None)

    cases = [
        ([made(27), made(25)], made(25)),  # The earlier one, to be safe,
        ([made(27), made(19)], made(27)),  # unless its day has passed without a report.
        ([made(27), made(19, actual="2")], made(19, actual="2")),
        ([made(27), made(27, hour=None)], made(27, hour=None)),
        ([made(27, "2"), made(27, None)], made(27, "2")),
        ([made(27, "2"), made(27, "3")], made(27, "2")),
    ]
    for entries, best in cases:
        assert choose(entries, Country.US, now) == best
        assert choose(entries[::-1], Country.US, now) == best


async def test_two_entries_for_a_period_make_one_event(enter: Enter) -> None:
    async with enter() as world:
        early, late = entry(20), entry(25)
        assert await world.collected(late, early) == 1
        assert await world.collected(early, late) == 0
        assert await world.event() == (due(early), "1.4512")


# The time of the report


@pytest.mark.parametrize(
    ("country", "day", "hour", "utc"),
    [
        # In New York, before and after both changes of the clocks in 2027.
        (Country.US, "2027-03-12", "amc", "2027-03-12T21:00"),
        (Country.US, "2027-03-15", "amc", "2027-03-15T20:00"),
        (Country.US, "2027-11-05", "amc", "2027-11-05T20:00"),
        (Country.US, "2027-11-08", "amc", "2027-11-08T21:00"),
        (Country.US, "2027-01-28", "bmo", "2027-01-28T05:00"),
        (Country.US, "2027-01-28", None, "2027-01-28T05:00"),
        (Country.US, "2027-01-28", "dmh", "2027-01-28T14:30"),
        # The day after Thanksgiving and Christmas Eve close early.
        (Country.US, "2027-11-26", "amc", "2027-11-26T18:00"),
        (Country.US, "2026-12-24", "amc", "2026-12-24T18:00"),
        (Country.US, "2028-07-03", "amc", "2028-07-03T17:00"),
        # The earliest and the latest such Friday, and the one before the earliest.
        (Country.US, "2029-11-23", "amc", "2029-11-23T18:00"),
        (Country.US, "2030-11-29", "amc", "2030-11-29T18:00"),
        (Country.US, "2030-11-22", "amc", "2030-11-22T21:00"),
        # In Germany, before and after both changes. The hour does not count.
        (Country.DE, "2027-03-26", "amc", "2027-03-25T23:00"),
        (Country.DE, "2027-03-29", "amc", "2027-03-28T22:00"),
        (Country.DE, "2027-10-29", "bmo", "2027-10-28T22:00"),
        (Country.DE, "2027-11-01", "bmo", "2027-10-31T23:00"),
        (Country.DE, "2027-01-28", None, "2027-01-27T23:00"),
        (Country.DE, "2027-01-28", "dmh", "2027-01-27T23:00"),
    ],
)
def test_the_earliest_time_of_a_report(
    country: Country, day: str, hour: str | None, utc: str
) -> None:
    expected = datetime.fromisoformat(utc).replace(tzinfo=UTC)
    assert report_time(country, date.fromisoformat(day), hour) == expected


def test_a_result_before_the_announced_hour_leaves_only_the_day() -> None:
    now = datetime(2027, 1, 28, 15, tzinfo=UTC)
    out = Entry("2027-Q1", date(2027, 1, 28), "amc", None, Decimal(1), None, None)
    assert _due(out, Country.US, now) == datetime(2027, 1, 28, 5, tzinfo=UTC)
    later = now + timedelta(hours=7)
    assert _due(out, Country.US, later) == datetime(2027, 1, 28, 21, tzinfo=UTC)


# When it is collected


async def test_without_a_key_it_is_off(enter: Enter) -> None:
    async with enter(finnhub_api_key=SecretStr(" ")) as world:
        (shown,) = (await world.client.get("/api/sources")).json()
        assert (shown["name"], shown["usable"]) == ("finnhub-earnings", False)
        assert shown["problem"] == "This source is not connected yet"


async def test_both_finnhub_sources_share_one_limit(
    enter: Enter, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert finnhub_news.PAUSE * 60 >= 60
    times: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        times.append(time.monotonic())
        news = request.url.path.endswith("news")
        return httpx.Response(200, json=[] if news else {"earningsCalendar": []})

    for module in (finnhub_earnings, finnhub_news):
        monkeypatch.setattr(module, "PAUSE", 0.3)
    changed = settings.model_copy(update={"finnhub_api_key": SecretStr(KEY)})
    async with enter() as world:
        sources = usable_sources(SOURCES, changed, Http(httpx.MockTransport(answer)))
        collector = Collector(sources, world.app.state.sessions)
        async with world.app.state.sessions() as session:
            company = await session.get_one(Company, 1)
        outcomes = await collector.collect(company)
    assert [(o.source, o.error) for o in outcomes] == [
        ("finnhub-earnings", None),
        ("finnhub-news", None),
    ]
    # A timer may wake up a clock tick early. Without a shared limit it would be next to nothing.
    assert times[1] - times[0] >= 0.28


async def test_it_finds_events_by_itself(enter: Enter) -> None:
    async with enter() as world:
        world.items.append(entry())
        world.app.state.collector.start_daily()
        async with asyncio.timeout(10):
            while not await world.rows("SELECT FROM collected_days"):  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        assert len(await world.events()) == 1
