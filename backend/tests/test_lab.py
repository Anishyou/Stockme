"""The Lab from request to answer, with real runs and the real database."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.lab import records
from tests.helpers import (
    COPY_RUN,
    CORRECTION,
    EPS_RESULT,
    INDEX_RESULT,
    ScriptedFake,
    add_event,
    add_lineup,
    add_result,
    document,
    is_judge,
    report_is_out,
    verdict,
)

NOTHING_LEFT_OUT = {
    "not_first_run": 0,
    "locked_late": 0,
    "time_disputed": 0,
    "not_reported_yet": 0,
    "result_missing": 0,
    "does_not_match": 0,
}


async def run(client: AsyncClient, app: FastAPI, event_id: int, lineup_id: int) -> dict[str, Any]:
    """A finished run with locked forecasts."""
    body = {"lineup_id": lineup_id, "documents": [document()]}
    started = await client.post(f"/api/events/{event_id}/runs", json=body)
    assert started.status_code == 202, started.text
    await app.state.runner.wait(started.json()["id"])
    shown: dict[str, Any] = (await client.get(f"/api/runs/{started.json()['id']}")).json()
    assert shown["status"] == "done"
    return shown


async def ask(client: AsyncClient, page: str, question: str = "eps_beat", **params: Any) -> Any:
    response = await client.get(f"/api/lab/{page}", params={"question": question, **params})
    assert response.status_code == 200, response.text
    return response.json()


async def test_from_a_run_to_the_scoreboard(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    chances = iter([0.6, 0.7, 0.9])
    fake.answer = lambda prompt, _: verdict(p := next(chances), 1 - p) if is_judge(prompt) else None
    fake.highest, fake.cost = Decimal("0.05"), Decimal("0.01")
    event_id = await add_event(client)
    lineup_id = await add_lineup(client, "news", "judge", "judge", "judge")
    forecast = (await run(client, app, event_id, lineup_id))["forecasts"][0]

    waiting = await ask(client, "scoreboard")
    assert waiting["events_with_result"] == 0
    assert waiting["versions"][0]["left_out"] == {**NOTHING_LEFT_OUT, "not_reported_yet": 1}
    assert waiting["versions"][0]["mean_brier"] is None

    await report_is_out(app, event_id)
    overdue = (await ask(client, "scoreboard"))["versions"][0]["left_out"]
    assert overdue == {**NOTHING_LEFT_OUT, "result_missing": 1}
    await add_result(client, event_id, EPS_RESULT)  # 1.50 against 1.45: a yes.
    await add_result(client, event_id, {**INDEX_RESULT, "share_change_pct": "-0.4"})  # A no.

    board = await ask(client, "scoreboard")
    [row] = board["versions"]
    assert (board["question"], board["events_with_result"]) == ("eps_beat", 1)
    assert (row["version"], row["lineup_name"], row["prompt_version"]) == (
        f"{lineup_id}:1",
        "Test",
        "1",
    )
    assert (row["events"], row["runs"], row["left_out"]) == (1, 1, NOTHING_LEFT_OUT)
    assert Decimal(row["cost_usd"]) == Decimal("0.04")
    for method in ("median", "geometric_mean", "mean"):
        expected = (1 - float(forecast[method])) ** 2
        assert row["mean_brier"][method] == pytest.approx(expected)
    assert row["mean_brier"]["median"] == pytest.approx(0.3**2)
    assert row["base_rate"]["mean_brier"] == pytest.approx(0.25)
    assert row["base_rate"]["comparison"]["verdict"] == "not_enough_data"
    assert row["base_rate"]["comparison"]["mean_difference"] == pytest.approx(0.09 - 0.25)

    other = (await ask(client, "scoreboard", "beats_index"))["versions"][0]
    assert other["mean_brier"]["median"] == pytest.approx(0.7**2)


async def test_an_estimate_edited_after_the_lock_changes_nothing(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    before = await ask(client, "scoreboard")
    edited = await client.patch(f"/api/events/{event_id}", json={"eps_estimate": "9.99"})
    assert edited.status_code == 200
    assert await ask(client, "scoreboard") == before


async def test_a_correction_changes_the_score(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_event(client)
    forecast = (await run(client, app, event_id, await add_lineup(client, "judge")))["forecasts"][0]
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    # Exactly the estimate is a no.
    await add_result(client, event_id, {**EPS_RESULT, "reported_eps": "1.45", **CORRECTION})
    [row] = (await ask(client, "scoreboard"))["versions"]
    assert row["mean_brier"]["median"] == pytest.approx(float(forecast["median"]) ** 2)


async def test_late_repeated_and_mismatched_forecasts_are_left_out_and_counted(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    chances = iter([0.6, 0.9, 0.7, 0.8])
    fake.answer = lambda _, __: verdict(p := next(chances), 1 - p)
    lineup_id = await add_lineup(client, "judge")
    repeated, late, mismatched = [
        await add_event_of(client, n, basis) for n, basis in enumerate(("ifrs", "ifrs", "adjusted"))
    ]
    await run(client, app, repeated, lineup_id)
    await run(client, app, repeated, lineup_id)
    await run(client, app, late, lineup_id)
    await run(client, app, mismatched, lineup_id)
    for event_id in (repeated, late, mismatched):
        ago = timedelta(days=1) if event_id == late else timedelta(0)
        await report_is_out(app, event_id, ago)
        await add_result(client, event_id, EPS_RESULT)

    [row] = (await ask(client, "scoreboard"))["versions"]
    assert (row["events"], row["runs"]) == (1, 4)
    assert row["mean_brier"]["median"] == pytest.approx(0.4**2)  # The first run, not the second.
    assert row["left_out"] == {
        "not_first_run": 1,
        "locked_late": 1,
        "time_disputed": 0,
        "not_reported_yet": 0,
        "result_missing": 0,
        "does_not_match": 1,
    }
    calibration = await ask(client, "calibration", version=row["version"])
    assert [g["forecasts"] for g in calibration["groups"]] == [0, 0, 0, 0, 0, 0, 1, 0, 0, 0]
    assert calibration["version"]["left_out"] == row["left_out"]


async def add_event_of(
    client: AsyncClient,
    number: int,
    basis: str = "ifrs",
    currency: str = "EUR",
    country: str = "DE",
) -> int:
    """An event of its own company."""
    company = {"name": f"Company {number}", "ticker": f"C{number}", "country": country}
    company_id = (await client.post("/api/companies", json=company)).json()["id"]
    body = {
        "period": "2027-Q1",
        "report_at": "2090-01-01T00:00:00Z",
        "eps_estimate": "1.45",
        "eps_basis": basis,
        "currency": currency,
    }
    created = await client.post(f"/api/companies/{company_id}/events", json=body)
    event_id: int = created.json()["id"]
    return event_id


async def test_a_result_about_another_index_scores_nothing(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    await report_is_out(app, event_id)
    async with app.state.sessions.begin() as session:
        await session.execute(text("UPDATE companies SET country = 'US'"))
    assert (await add_result(client, event_id, INDEX_RESULT))["index_name"] == "S&P 500"
    [row] = (await ask(client, "scoreboard", "beats_index"))["versions"]
    assert row["left_out"] == {**NOTHING_LEFT_OUT, "does_not_match": 1}


@pytest.mark.parametrize(
    "attack",
    [
        "UPDATE agent_calls SET prompt_version = '0'",
        "INSERT INTO agent_calls (run_id, agent_id, prompt_version, reserved_usd, cost_usd) "
        "SELECT run_id, agent_id, '0', 0, 0 FROM agent_calls",
    ],
)
async def test_a_forecast_stays_with_its_version(
    client: AsyncClient, app: FastAPI, attack: str
) -> None:
    event_id = await add_event(client)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    before = await ask(client, "scoreboard")
    async with app.state.sessions.begin() as session:
        await session.execute(text(attack))
    assert await ask(client, "scoreboard") == before


async def test_new_prompts_make_a_new_version(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    chances = iter([0.6, 0.9])
    fake.answer = lambda _, __: verdict(p := next(chances), 1 - p)
    event_id = await add_event(client)
    lineup_id = await add_lineup(client, "judge")
    await run(client, app, event_id, lineup_id)
    monkeypatch.setattr("stockme.api.starting.PROMPT_VERSION", "2")
    await run(client, app, event_id, lineup_id)
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)

    rows = (await ask(client, "scoreboard"))["versions"]
    assert [(r["version"], r["events"], r["mean_brier"]["median"]) for r in rows] == [
        (f"{lineup_id}:2", 1, pytest.approx(0.1**2)),
        (f"{lineup_id}:1", 1, pytest.approx(0.4**2)),
    ]
    assert all(r["left_out"] == NOTHING_LEFT_OUT for r in rows)


async def test_the_first_forecast_is_the_first_to_lock_and_not_the_lowest_number(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    async with app.state.sessions.begin() as session:
        run_id = await session.scalar(
            text(
                COPY_RUN.replace("(event_id,", "(prompt_version, event_id,").replace(
                    "SELECT ", "SELECT '1', "
                )
            )
        )
        await session.execute(
            text(
                "INSERT INTO forecasts (id, run_id, event_id, question, median, geometric_mean, "
                "mean, eps_estimate, eps_basis, currency, report_at, statement, digest) "
                "SELECT -1, :run, event_id, question, 0.123456, mean, mean, eps_estimate, "
                "eps_basis, currency, report_at, statement, digest "
                "FROM forecasts WHERE question = 'eps_beat'"
            ),
            {"run": run_id},
        )
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    [row] = (await ask(client, "scoreboard"))["versions"]
    assert (row["events"], row["left_out"]["not_first_run"]) == (1, 1)
    assert row["mean_brier"]["median"] != pytest.approx((1 - 0.123456) ** 2)


async def test_reports_in_two_countries_are_two_seasons(client: AsyncClient, app: FastAPI) -> None:
    lineup_id = await add_lineup(client, "judge")
    for number, country in enumerate(("DE", "US")):
        event_id = await add_event_of(client, number, country=country)
        await run(client, app, event_id, lineup_id)
        await report_is_out(app, event_id)
        await add_result(client, event_id, EPS_RESULT)
    [row] = (await ask(client, "scoreboard"))["versions"]
    comparison = row["base_rate"]["comparison"]
    assert (comparison["shared_events"], comparison["clusters"]) == (2, 2)
    # Neither country learned from the other: 50% for both.
    assert row["base_rate"]["mean_brier"] == pytest.approx(0.25)


@pytest.mark.parametrize(
    ("basis", "currency", "share"),
    [("ifrs", "EUR", 6 / 11), ("adjusted", "EUR", 0.5), ("ifrs", "USD", 0.5)],
)
async def test_the_base_rate_learns_only_if_the_events_own_estimate_fits(
    client: AsyncClient, app: FastAPI, basis: str, currency: str, share: float
) -> None:
    unforecast = await add_event_of(client, 1, basis, currency)
    await report_is_out(app, unforecast, timedelta(hours=1))
    await add_result(client, unforecast, EPS_RESULT)
    event_id = await add_event_of(client, 2)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    [row] = (await ask(client, "scoreboard"))["versions"]
    assert row["base_rate"]["mean_brier"] == pytest.approx((1 - share) ** 2)


@pytest.mark.parametrize("page", ["scoreboard", "leaderboard"])
async def test_an_answer_shows_one_moment(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    """A result that is recorded between two queries is not half in the answer."""
    event_id = await add_event(client)
    await run(client, app, event_id, await add_lineup(client, "judge"))
    await report_is_out(app, event_id)
    before = await ask(client, page)
    read_results = records._results

    async def record_first(*args: Any) -> Any:
        monkeypatch.undo()
        await add_result(client, event_id, EPS_RESULT)
        return await read_results(*args)

    monkeypatch.setattr(records, "_results", record_first)
    assert await ask(client, page) == before
    assert await ask(client, page) != before


async def test_empty_data_gives_empty_answers(client: AsyncClient, app: FastAPI) -> None:
    for question in ("eps_beat", "beats_index"):
        board = await ask(client, "scoreboard", question)
        assert board == {"question": question, "events_with_result": 0, "versions": []}
        ranking = await ask(client, "leaderboard", question, lineup_id=1)
        assert ranking["entries"] == []
        assert ranking["not_ranked_because"] == "There are no shared events yet"
    named = await ask(client, "leaderboard", model=["fake:x", "fake:y", "fake:x"])
    assert [(e["model"], e["forecasts"]) for e in named["entries"]] == [
        ("fake:x", 0),
        ("fake:y", 0),
    ]

    # Two versions without any forecast that can be scored, one of them without a forecast.
    event_id = await add_event(client)
    first, second = [await add_lineup(client, "judge", model=f"fake:{n}") for n in "ab"]
    await run(client, app, event_id, first)
    app.state.runner.tools.providers["fake"].answer = lambda _, __: "{}"
    body = {"lineup_id": second, "documents": [document()]}
    failed = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()
    await app.state.runner.wait(failed["id"])

    rows = (await ask(client, "scoreboard"))["versions"]
    assert [(r["lineup_id"], r["runs"], r["events"]) for r in rows] == [
        (second, 1, 0),
        (first, 1, 0),
    ]
    duel = await ask(client, "compare", first=f"{first}:1", second=f"{second}:1")
    assert duel["comparison"]["no_interval_because"] == "There are no shared events yet"
    assert duel["comparison"]["mean_difference"] is None
    assert duel["further_results"]["more"] == 30
    assert (await ask(client, "calibration", version=f"{first}:1"))["groups"] == []


async def test_requests_that_make_no_sense_are_refused(client: AsyncClient) -> None:
    async def status(path: str) -> int:
        return (await client.get(f"/api/lab/{path}")).status_code

    assert await status("scoreboard") == 422
    assert await status("scoreboard?question=whatever") == 422
    assert await status("calibration?question=eps_beat&version=1:1") == 404
    assert await status("compare?question=eps_beat&first=1:1&second=2:1") == 404
    assert await status("compare?question=eps_beat&first=1:1&second=1:1") == 422
    assert await status(f"leaderboard?question=eps_beat&lineup_id={10**30}") == 422


async def test_a_model_that_sits_twice_answers_from_the_lower_seat(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_event(client)
    first = await add_lineup(client, "news", "judge", "judge")
    second = await add_lineup(client, "judge", model="fake:other")
    third = await add_lineup(client, "judge")
    fake.answer = lambda prompt, number: verdict(number / 10, 0.5) if is_judge(prompt) else None
    shown = await run(client, app, event_id, first)
    assert shown["forecasts"][0]["votes"][0] != shown["forecasts"][0]["votes"][1]
    fake.answer = lambda _, __: verdict(0.9, 0.1)
    await run(client, app, event_id, second)
    fake.answer = lambda _, __: verdict(0.2, 0.8)
    await run(client, app, event_id, third)
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)

    lower_seat = float(shown["forecasts"][0]["votes"][0]["probability"])
    board = await ask(client, "leaderboard")
    scores = {e["model"]: e["mean_brier"] for e in board["entries"]}
    assert scores == {
        "fake:other": pytest.approx(0.1**2),
        "fake:steady": pytest.approx((1 - lower_seat) ** 2),
    }
    held = await ask(client, "leaderboard", lineup_id=third)
    assert [(e["model"], e["mean_brier"]) for e in held["entries"]] == [
        ("fake:steady", pytest.approx(0.8**2))
    ]


# Years of reports, which no test can wait for: 90 events over 6 quarters and two lineups
# with a judge each. The triggers are off meanwhile, so that forecasts can be old.
YEARS = """
    INSERT INTO companies (name, ticker, country)
    SELECT 'Company ' || n, 'C' || n, 'US' FROM generate_series(1, 90) n;
    INSERT INTO earnings_events (company_id, period, report_at, eps_estimate, eps_basis, currency)
    SELECT id, '2024-Q1', '2024-02-01'::timestamptz + (id % 6) * interval '91 days',
        1, 'gaap', 'USD' FROM companies;
    INSERT INTO lineups (name) VALUES ('Good'), ('Plain');
    INSERT INTO lineup_agents (lineup_id, position, role, model)
    SELECT id, 1, 'judge', 'fake:' || lower(name) FROM lineups;
    INSERT INTO runs (event_id, lineup_id, prompt_version, status, budget_usd, eps_basis,
        currency, started_at)
    SELECT e.id, l.id, '1', 'done', 1, 'gaap', 'USD', e.report_at - interval '1 day'
    FROM earnings_events e, lineups l;
    INSERT INTO run_documents (run_id, name, title, url, published_at, text)
    SELECT id, 'D1', 'Report', 'https://example.com', started_at, 'About ' || event_id FROM runs;
    INSERT INTO run_agents (run_id, agent_id, state)
    SELECT r.id, a.id, 'done' FROM runs r JOIN lineup_agents a USING (lineup_id);
    INSERT INTO agent_calls (run_id, agent_id, prompt_version, reserved_usd, cost_usd, cost_known)
    SELECT run_id, agent_id, '1', 1, 0.01, true FROM run_agents;
    INSERT INTO forecasts (run_id, event_id, question, median, geometric_mean, mean, eps_estimate,
        eps_basis, currency, report_at, locked_at, statement, digest)
    SELECT r.id, e.id, 'eps_beat', p, p, p, 1, 'gaap', 'USD', e.report_at, r.started_at,
        '{}', encode(sha256('{}'), 'hex')
    FROM runs r JOIN earnings_events e ON e.id = r.event_id,
        LATERAL (SELECT CASE WHEN r.lineup_id = 2 THEN 0.5 + e.id % 5 / 100.0
            WHEN e.id % 2 = 0 THEN 0.8 + e.id % 7 / 100.0 ELSE 0.3 - e.id % 7 / 100.0 END AS p);
    INSERT INTO votes
    SELECT f.id, a.id, f.median, 1 - f.median, f.median
    FROM forecasts f JOIN runs r ON r.id = f.run_id JOIN lineup_agents a USING (lineup_id);
    INSERT INTO results (event_id, question, number, reported_eps, eps_basis, currency,
        event_eps_estimate, event_eps_basis, event_currency, source_url)
    SELECT id, 'eps_beat', 1, CASE WHEN id % 2 = 0 THEN 2 ELSE 0 END, 'gaap', 'USD',
        1, 'gaap', 'USD', 'https://example.com' FROM earnings_events
"""


@pytest.fixture
async def years(app: FastAPI) -> None:
    async with app.state.sessions.begin() as session:
        tables = ("lineup_agents", "forecasts", "votes")
        for table in tables:
            await session.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
        for statement in YEARS.split(";\n"):
            await session.execute(text(statement))
        await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        for table in tables:
            await session.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))


async def test_years_of_results_are_enough_for_a_verdict(
    client: AsyncClient, years: None, queries: list[str]
) -> None:
    plain, good = (await ask(client, "scoreboard"))["versions"]
    assert (plain["lineup_name"], good["lineup_name"]) == ("Plain", "Good")
    assert (good["events"], good["runs"], good["cost_usd"]) == (90, 90, "0.90000000")
    against = good["base_rate"]["comparison"]
    assert (against["verdict"], against["clusters"]) == ("first_better", 6)
    assert len(queries) == 3

    queries.clear()
    duel = await ask(client, "compare", first=good["version"], second=plain["version"])
    assert duel["comparison"]["verdict"] == "first_better"
    assert duel["comparison"]["interval"]["high"] < 0
    assert duel["further_results"] is None
    assert len(queries) == 3

    queries.clear()
    board = await ask(client, "leaderboard")
    assert [(e["model"], e["rank"], e["standing"]) for e in board["entries"]] == [
        ("fake:good", 1, "leader"),
        ("fake:plain", 2, "behind_leader"),
    ]
    assert board["shared_events"] == 90
    assert [e["cost_per_event_usd"] for e in board["entries"]] == ["0.01000000"] * 2
    assert len(queries) == 4

    groups = (await ask(client, "calibration", version=good["version"]))["groups"]
    assert sum(g["forecasts"] for g in groups) == 90


async def test_beside_the_others_says_what_the_other_pages_say(
    client: AsyncClient, years: None, queries: list[str]
) -> None:
    plain, good = (await ask(client, "scoreboard"))["versions"]
    assert (plain["one_model"], good["one_model"]) == ("fake:plain", "fake:good")
    duel = await ask(client, "compare", first=good["version"], second=plain["version"])
    queries.clear()
    lab = await ask(client, "beside", version=good["version"])
    assert len(queries) == 5  # One of them for what was read.
    assert lab["version"] == {name: good[name] for name in lab["version"]}

    base, polymarket, alone = lab["beside"]
    assert base["comparison"] == good["base_rate"]["comparison"]
    assert base["mean_errors"] == {
        "version": pytest.approx(good["mean_brier"]["median"]),
        "other": pytest.approx(good["base_rate"]["mean_brier"]),
    }
    assert alone["comparison"] == duel["comparison"]
    assert (alone["other"], alone["further_results"]) == (duel["second"], None)
    # Nobody has looked up a price for any of these forecasts.
    assert (polymarket["mean_errors"], polymarket["comparison"]["shared_events"]) == (None, 0)
    [missing] = polymarket["left_out"]
    assert (missing["reason"], missing["events"]) == ("not_asked", 90)
