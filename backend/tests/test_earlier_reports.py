"""The calendar source says that a report came before the time of its event."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.models import Country
from stockme.sources.earlier_reports import Line, Refusal, earlier_report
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
    found = earlier_report(said, None, Country.US, ours, None)
    assert (found and found.report_at) == earliest


@pytest.mark.parametrize(
    ("seen", "earliest", "hour"),
    [
        # The numbers were there at noon, so they did not come after the close.
        (line("amc", eps_actual=OUT, taken_at=moment(12)), moment(0), None),
        (line(None, eps_actual=OUT, taken_at=moment(12)), moment(0), None),
        (line("bmo", eps_actual=OUT, taken_at=moment(12)), moment(0), "bmo"),
        (line("dmh", eps_actual=OUT, taken_at=moment(12)), moment(9, 30), "dmh"),
        (line("amc", eps_actual=OUT, taken_at=moment(17)), moment(16), "amc"),
    ],
)
@pytest.mark.parametrize(
    "newest", [line("amc"), line("amc", AFTER), line(None, day=date(2027, 2, 9))]
)
def test_numbers_that_were_there_stay_there(
    seen: Line, earliest: datetime, hour: str | None, newest: Line
) -> None:
    ours = moment(18)
    found = earlier_report(newest, seen, Country.US, ours, None)
    assert found
    assert (found.report_at, found.hour, found.seen_at) == (earliest, hour, seen.taken_at)
    # The owner knew of it when they kept our time, whatever the source stores after that.
    kept = Refusal(found.report_at, moment(20))
    assert earlier_report(newest, seen, Country.US, ours, kept) is None
    too_early = Refusal(found.report_at, moment(11))
    assert earlier_report(newest, seen, Country.US, ours, too_early) == found


def test_a_german_hour_means_nothing() -> None:
    evening = moment(23, 59, zone=BERLIN)
    assert earlier_report(line("bmo"), None, Country.DE, evening, None) is None
    found = earlier_report(line("amc"), None, Country.DE, evening + timedelta(minutes=1), None)
    assert found
    assert found.report_at == moment(0, zone=BERLIN)


def test_a_refused_time_stays_refused_until_the_source_names_another() -> None:
    ours = moment(9, day=AFTER)
    kept = Refusal(moment(16), moment(10, day=AFTER))
    assert earlier_report(line("amc"), None, Country.US, ours, kept) is None
    assert earlier_report(line("bmo"), None, Country.US, ours, kept)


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

    async def source_says(
        self, day: date, hour: str | None = None, *, at: datetime | None = None, **figures: str
    ) -> None:
        """`at`: when it was collected, if not now."""
        trigger = "ALTER TABLE estimate_snapshots {} TRIGGER estimate_snapshots_date"
        at = at or datetime.now(UTC)
        await self.execute(trigger.format("DISABLE"))
        await self.execute(
            "INSERT INTO estimate_snapshots (company_id, source, period, day, number, taken_at, "
            "report_date, hour, eps_estimate, eps_actual) "
            "SELECT 1, 'finnhub-earnings', '2027-Q1', :on, count(*) + 1, :at, :day, :hour, "
            "CAST(:estimate AS numeric), CAST(:actual AS numeric) FROM estimate_snapshots",
            on=at.astimezone(UTC).date(),
            at=at,
            day=day,
            hour=hour,
            estimate=figures.get("estimate"),
            actual=figures.get("actual"),
        )
        await self.execute(trigger.format("ENABLE ALWAYS"))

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

    async def decision(self) -> dict[str, Any] | None:
        event = (await self.client.get(f"/api/events/{self.event_id}")).json()
        found: dict[str, Any] | None = event["time_decision"]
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
        "seen_at": None,
    }
    event = (await client.get(f"/api/events/{page.event_id}")).json()
    assert datetime.fromisoformat(event["report_at"]) == ours
    assert await page.why(between) == {"time_disputed"}
    assert await page.why(early) == {None}
    board = (await client.get("/api/lab/scoreboard", params={"question": "eps_beat"})).json()
    left_out = [(v["events"], v["left_out"]["time_disputed"]) for v in board["versions"]]
    assert left_out == [(0, 1), (1, 0)]

    # The owner keeps our time.
    kept = await page.patch(refused_source_time=source_time.isoformat())
    assert datetime.fromisoformat(kept["time_decision"]["refused_source_time"]) == source_time
    assert datetime.fromisoformat(kept["report_at"]) == ours
    assert kept["earlier_report"] is None
    assert (await page.earlier(), await page.why(between)) == (None, {None})
    # Yet another time opens the question again.
    await page.source_says(before, None)
    assert await page.earlier()
    assert await page.why(early) == await page.why(between) == {"time_disputed"}

    # The owner corrects our time. Then the locks are simply late.
    await page.patch(report_at=moment(0, day=before, zone=BERLIN).isoformat())
    assert (await page.earlier(), await page.why(early)) == (None, {"locked_late"})


D = (datetime.now(BERLIN) - timedelta(days=6)).date()  # The day of the report below.


def later(days: int) -> date:
    return D + timedelta(days=days)


@pytest.fixture
async def seen(client: AsyncClient, app: FastAPI) -> tuple[Page, int]:
    """The source had the EPS at noon, a forecast locked at 14:00, and our time is 17:00."""
    page = Page(client, app, await add_event(client))
    run_id = await page.forecast("fake:steady", moment(14, day=D, zone=BERLIN))
    await page.move(moment(17, day=D, zone=BERLIN))
    yesterday = moment(12, day=later(-1), zone=BERLIN)
    await page.source_says(D, "amc", at=yesterday, estimate="1.4")
    await page.source_says(D, "amc", at=moment(12, day=D, zone=BERLIN), estimate="1.4", actual="2")
    return page, run_id


@pytest.mark.parametrize(
    "rows",
    [
        [(D, "amc", {"estimate": "1.4", "actual": "2"})] * 4,
        [(D, "amc", {"estimate": "1.5", "actual": "2"}), (D, "amc", {"actual": "2.1"})],
        [(later(1), "amc", {"actual": "2"}), (later(1), None, {"actual": "2"})],
        [(D, None, {"actual": "2"}), (D, "bmo", {"actual": "2"})],
        [(D, "amc", {"estimate": "1.4"}), (D, "amc", {})],
        [(D, "amc", {"actual": "2"}), (D, "amc", {}), (D, "amc", {"actual": "2"})],
        [(later(30), "amc", {"estimate": "1.4"})],
    ],
    ids=["same", "figures", "date", "hour", "eps gone", "eps gone and back", "another date"],
)
async def test_the_first_sighting_is_not_forgotten(
    client: AsyncClient,
    seen: tuple[Page, int],
    rows: list[tuple[date, str | None, dict[str, str]]],
) -> None:
    page, run_id = seen
    for result in (EPS_RESULT, INDEX_RESULT):
        await add_result(client, page.event_id, result)
    first = await page.earlier()
    assert first
    assert datetime.fromisoformat(first["report_at"]) == moment(0, day=D, zone=BERLIN)
    assert datetime.fromisoformat(first["seen_at"]) == moment(12, day=D, zone=BERLIN)
    assert first["hour"] is None  # Not after the close, if it was there at noon.
    for days, (day, hour, figures) in enumerate(rows, start=1):
        await page.source_says(day, hour, at=moment(9, day=later(days), zone=BERLIN), **figures)
        assert await page.earlier() == first
        assert await page.why(run_id) == {"time_disputed"}
        board = (await client.get("/api/lab/scoreboard", params={"question": "eps_beat"})).json()
        assert [v["left_out"]["time_disputed"] for v in board["versions"]] == [1]

    # Only the owner ends it.
    await page.patch(refused_source_time=first["report_at"])
    assert await page.why(run_id) == {None}
    await page.source_says(D, "amc", actual="2")
    assert (await page.earlier(), await page.why(run_id)) == (None, {None})


async def test_an_eps_that_proves_nothing(client: AsyncClient, app: FastAPI) -> None:
    page = Page(client, app, await add_event(client))
    run_id = await page.forecast("fake:steady", moment(14, day=D, zone=BERLIN))
    await page.move(moment(17, day=D, zone=BERLIN))
    noon = moment(12, day=D, zone=BERLIN)
    # Before its own date, of the last quarter under this name, or first seen after our time.
    await page.source_says(later(1), "amc", at=noon, actual="2")
    await page.source_says(later(-90), "amc", at=noon, actual="2")
    await page.source_says(D, "amc", at=moment(17, 1, day=D, zone=BERLIN), actual="2")
    await page.source_says(D, "amc", at=moment(12, day=later(1), zone=BERLIN), actual="2")
    assert (await page.earlier(), await page.why(run_id)) == (None, {"result_missing"})


async def test_only_the_time_that_the_source_names_can_be_refused(
    client: AsyncClient, seen: tuple[Page, int]
) -> None:
    page, run_id = seen
    url = f"/api/events/{page.event_id}"
    midnight = moment(0, day=D, zone=BERLIN)
    for other in (midnight + timedelta(seconds=1), moment(12, day=D, zone=BERLIN), later(300)):
        sent = other if isinstance(other, datetime) else moment(0, day=other)
        refused = await client.patch(url, json={"refused_source_time": sent.isoformat()})
        assert refused.status_code == 409
        assert f"It now names {midnight.astimezone(UTC).isoformat()}" in refused.json()["detail"]
    assert await page.decision() is None

    await page.patch(refused_source_time=midnight.isoformat())
    kept = await page.decision()
    assert kept
    await page.patch(refused_source_time=midnight.isoformat())  # The same again.
    assert await page.decision() == kept
    refused = await client.patch(
        url, json={"refused_source_time": later(-1).isoformat() + "T00:00Z"}
    )
    assert "It names none now" in refused.json()["detail"]

    # Going back.
    back = await page.patch(refused_source_time=None)
    assert back["time_decision"]["refused_source_time"] is None
    assert back["earlier_report"]
    assert await page.why(run_id) == {"time_disputed"}


async def test_two_times_are_two_decisions(seen: tuple[Page, int]) -> None:
    """The second must not bring the first one back."""
    page, run_id = seen
    await page.move(moment(17, day=later(3), zone=BERLIN))
    await page.source_says(later(1))
    first = await page.earlier()
    assert first
    assert first["seen_at"]
    await page.patch(refused_source_time=first["report_at"])
    second = await page.earlier()
    assert second
    assert (second["report_date"], second["seen_at"]) == (later(1).isoformat(), None)
    await page.patch(refused_source_time=second["report_at"])
    assert await page.earlier() is None
    assert await page.why(run_id) == {"result_missing"}


async def test_a_decision_says_whether_the_result_was_known(
    client: AsyncClient, app: FastAPI
) -> None:
    page = Page(client, app, await add_event(client))
    run_id = await page.forecast("fake:steady", moment(14, day=D, zone=BERLIN))
    ours, source_time = (moment(9, day=later(n), zone=BERLIN) for n in (1, 0))
    source_time = source_time.replace(hour=0)
    await page.move(ours)
    await page.source_says(D)
    await page.patch(eps_estimate="1.46")  # No decision about the time.
    assert await page.decision() is None

    await page.patch(refused_source_time=source_time.isoformat())
    decision = await page.decision()
    assert decision
    assert not decision["result_was_known"]
    for result in (EPS_RESULT, INDEX_RESULT):
        await add_result(client, page.event_id, result)
    assert await page.decision() == decision  # It was not known then.

    # Taking it back drops the forecast from the score, so that leaves a trace as well, which
    # moving our time a little does not remove.
    await page.patch(refused_source_time=None)
    for time in (ours, ours + timedelta(minutes=5), ours):
        await page.patch(report_at=time.isoformat())
        back = await page.decision()
        assert back
        assert (back["refused_source_time"], back["result_was_known"]) == (None, True)
        assert await page.why(run_id) == {"time_disputed"}
    await page.patch(refused_source_time=source_time.isoformat())
    decision = await page.decision()
    assert decision
    assert decision["result_was_known"]

    # The other way to decide.
    await page.patch(report_at=source_time.isoformat())
    decision = await page.decision()
    assert decision
    assert (decision["refused_source_time"], decision["result_was_known"]) == (None, True)
    assert await page.why(run_id) == {"locked_late"}
    # Back again: the question is open.
    await page.patch(report_at=ours.isoformat())
    decision = await page.decision()
    assert decision
    assert decision["result_was_known"]
    assert await page.earlier()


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
