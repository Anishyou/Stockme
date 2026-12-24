"""The calendar source says that a report came before the time of its event."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.models import Country
from stockme.sources.earlier_reports import Line, earlier_report
from tests.helpers import EPS_RESULT, INDEX_RESULT, add_event, add_lineup, add_result, document
from tests.price_helpers import move_lock

DAY = date(2026, 11, 10)
NEW_YORK, BERLIN = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")


def moment(hour: int, minute: int = 0, day: date = DAY, zone: ZoneInfo = NEW_YORK) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)


def line(hour: str | None, day: date = DAY, **changes: Any) -> Line:
    fields = {"eps_actual": None, "taken_at": moment(12, day=DAY + timedelta(days=5)), **changes}
    return Line("finnhub-earnings", day, hour, **fields)


AFTER = DAY + timedelta(days=1)
OUT = Decimal("1.5")


@pytest.mark.parametrize(
    ("said", "ours", "earliest"),
    [
        # The part of the day that is named has to lie before our time as a whole.
        (line("bmo"), moment(9, 30), moment(0)),
        (line("bmo"), moment(9, 29), None),
        (line("dmh"), moment(16), moment(9, 30)),
        (line("dmh"), moment(15, 59), None),
        (line("amc"), moment(0, day=AFTER), moment(16)),
        (line("amc"), moment(23, 59), None),
        (line("amc"), moment(16), None),
        (line(None), moment(0, day=AFTER), moment(0)),
        (line(None), moment(16), None),
        # A later time is for another day.
        (line("amc"), moment(9, 30), None),
        # The result was there at noon, so it did not come after the close.
        (line("amc", eps_actual=OUT, taken_at=moment(12)), moment(16), moment(0)),
        (line(None, eps_actual=OUT, taken_at=moment(12)), moment(16), moment(0)),
        (line("amc", eps_actual=OUT, taken_at=moment(17)), moment(18), moment(16)),
        (line("amc", eps_actual=OUT), moment(16), None),
        # A result before its date makes no sense.
        (
            line("amc", eps_actual=OUT, taken_at=moment(12, day=DAY - timedelta(1))),
            moment(16),
            None,
        ),
        # Three weeks away it is another report.
        (line("amc"), moment(16, day=DAY + timedelta(days=21)), moment(16)),
        (line("amc"), moment(16, 1, day=DAY + timedelta(days=21)), None),
    ],
)
def test_only_a_time_that_is_earlier_as_a_whole(
    said: Line, ours: datetime, earliest: datetime | None
) -> None:
    found = earlier_report(said, Country.US, ours, None)
    assert (found and found.report_at) == earliest


def test_a_german_hour_means_nothing() -> None:
    evening = moment(23, 59, zone=BERLIN)
    assert earlier_report(line("bmo"), Country.DE, evening, None) is None
    found = earlier_report(line("amc"), Country.DE, evening + timedelta(minutes=1), None)
    assert found
    assert found.report_at == moment(0, zone=BERLIN)


def test_a_refused_time_stays_refused_until_the_source_names_another() -> None:
    ours = moment(9, day=AFTER)
    assert earlier_report(line("amc"), Country.US, ours, moment(16)) is None
    assert earlier_report(line("bmo"), Country.US, ours, moment(16))


class Page:
    def __init__(self, client: AsyncClient, app: FastAPI, event_id: int) -> None:
        self.client, self.app, self.event_id = client, app, event_id

    async def forecast(self, model: str, locked_at: datetime) -> int:
        lineup_id = await add_lineup(self.client, "judge", model=model)
        body = {"lineup_id": lineup_id, "documents": [document()]}
        response = await self.client.post(f"/api/events/{self.event_id}/runs", json=body)
        run_id: int = response.json()["id"]
        await self.app.state.runner.wait(run_id)
        await move_lock(self.app, run_id, locked_at)
        return run_id

    async def move(self, report_at: datetime) -> None:
        """As time goes by. The event itself cannot be moved like this once it has passed."""
        await self.execute(
            "UPDATE earnings_events SET report_at = :at WHERE id = :id",
            at=report_at,
            id=self.event_id,
        )

    async def source_says(self, day: date, hour: str | None) -> None:
        await self.execute(
            "INSERT INTO estimate_snapshots (company_id, source, period, report_date, hour) "
            "VALUES (1, 'finnhub-earnings', '2027-Q1', :day, :hour)",
            day=day,
            hour=hour,
        )

    async def execute(self, statement: str, **values: Any) -> None:
        async with self.app.state.sessions.begin() as session:
            await session.execute(text(statement), values)

    async def why(self, run_id: int) -> set[str | None]:
        run = (await self.client.get(f"/api/runs/{run_id}")).json()
        return {forecast["scoring"]["not_scored_because"] for forecast in run["forecasts"]}

    async def earlier(self) -> dict[str, Any] | None:
        event = (await self.client.get(f"/api/events/{self.event_id}")).json()
        found: dict[str, Any] | None = event["earlier_report"]
        return found

    async def patch(self, **changes: Any) -> dict[str, Any]:
        response = await self.client.patch(f"/api/events/{self.event_id}", json=changes)
        assert response.status_code == 200, response.text
        shown: dict[str, Any] = response.json()
        return shown


async def test_a_forecast_in_between_waits_for_the_owner(client: AsyncClient, app: FastAPI) -> None:
    page = Page(client, app, await add_event(client))
    today = datetime.now(BERLIN).date()
    before, day, after = (today - timedelta(days=n) for n in (4, 3, 2))
    ours = moment(9, day=after, zone=BERLIN)
    early = await page.forecast("fake:early", moment(12, day=before, zone=BERLIN))
    between = await page.forecast("fake:between", moment(12, day=day, zone=BERLIN))
    await page.move(ours)
    for result in (EPS_RESULT, INDEX_RESULT):
        await add_result(client, page.event_id, result)
    await page.source_says(after, "bmo")
    assert (await page.earlier(), await page.why(between)) == (None, {None})

    # The source corrects itself. Nothing moves, but the forecast in between does not count.
    await page.source_says(day, None)
    source_time = moment(0, day=day, zone=BERLIN)
    earlier = await page.earlier()
    assert earlier
    assert datetime.fromisoformat(earlier.pop("report_at")) == source_time
    assert earlier == {
        "source": "finnhub-earnings",
        "report_date": day.isoformat(),
        "hour": None,
    }
    event = (await client.get(f"/api/events/{page.event_id}")).json()
    assert datetime.fromisoformat(event["report_at"]) == ours
    assert await page.why(between) == {"time_disputed"}
    assert await page.why(early) == {None}
    board = (await client.get("/api/lab/scoreboard", params={"question": "eps_beat"})).json()
    left_out = [(v["events"], v["left_out"]["time_disputed"]) for v in board["versions"]]
    assert left_out == [(0, 1), (1, 0)]

    # The owner keeps our time.
    assert (await page.patch(refused_source_time=source_time.isoformat()))["report_at"]
    assert (await page.earlier(), await page.why(between)) == (None, {None})
    # Yet another time opens the question again.
    await page.source_says(before, None)
    assert await page.earlier()
    assert await page.why(early) == await page.why(between) == {"time_disputed"}

    # The owner corrects our time. Then the locks are simply late.
    await page.patch(report_at=moment(0, day=before, zone=BERLIN).isoformat())
    assert (await page.earlier(), await page.why(early)) == (None, {"locked_late"})


async def test_it_is_said_before_the_report_as_well(client: AsyncClient, app: FastAPI) -> None:
    """Then there is still time to correct it, and what is locked already still counts."""
    page = Page(client, app, await add_event(client))
    lineup_id = await add_lineup(client, "judge")
    body = {"lineup_id": lineup_id, "documents": [document()]}
    run_id = (await client.post(f"/api/events/{page.event_id}/runs", json=body)).json()["id"]
    await app.state.runner.wait(run_id)
    await page.source_says((datetime.now(BERLIN) + timedelta(days=20)).date(), "bmo")
    assert await page.earlier()
    assert await page.why(run_id) == {"not_reported_yet"}
