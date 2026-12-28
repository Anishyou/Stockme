"""What a look back may cost, and what happens if several things begin at once or stop midway."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from stockme.config import Settings
from stockme.db import NO_IDEA, NOT_ITS_RESULT, ROW_NEVER_CHANGES, UNIQUE_VIOLATION, error_code
from stockme.forecasting.monthly import wait_for_turn
from stockme.main import create_app
from tests.helpers import CORRECTION, EPS_RESULT, ScriptedFake, add_event, add_lineup, document
from tests.helpers import add_result as add_a_result
from tests.look_back_helpers import (
    PAID,
    Priced,
    answering,
    end,
    explained,
    is_look_back,
    look_back,
    looks,
    press,
    scored,
)

LAST_MONTH = "date_trunc('month', now(), 'UTC') - interval '1 microsecond'"
NO = 0.3


@pytest.fixture
def paid() -> Priced:
    provider = Priced()
    provider.answer = answering(NO, explained())
    return provider


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake, paid: Priced) -> AsyncIterator[FastAPI]:
    fake.answer = answering(NO, explained())
    app = create_app(settings, {"fake": fake, "openrouter": paid})
    async with app.router.lifespan_context(app):
        app.state.look_backs.tools = replace(app.state.look_backs.tools, pauses=(0.0, 0.0))
        yield app


async def limit(client: AsyncClient, amount: str) -> None:
    assert (await client.put("/api/budget", json={"limit_usd": amount})).status_code == 200


async def money(client: AsyncClient) -> tuple[Decimal, Decimal, Decimal]:
    shown = (await client.get("/api/budget")).json()
    names = ("spent_usd", "open_runs_usd", "left_usd")
    spent, still_open, left = (Decimal(shown[name]) for name in names)
    return spent, still_open, left


async def in_flight(provider: ScriptedFake, count: int = 1) -> None:
    async with asyncio.timeout(10):
        while provider.active < count:  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.005)


async def change(app: FastAPI, *statements: str) -> None:
    async with app.state.sessions.begin() as session:
        for statement in statements:
            await session.execute(text(statement))


async def ask(app: FastAPI, question: str) -> Any:
    async with app.state.sessions() as session:
        return await session.scalar(text(question))


async def test_without_a_monthly_budget_only_free_models_look_back(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    run = await scored(client, app)
    refused = await press(client, run, PAID)
    assert refused.status_code == 409
    assert "There is no monthly budget, so only free models can run" in refused.json()["detail"]
    assert paid.prompts == []
    assert (await looks(client, run))["running"] is None
    assert (await press(client, run)).status_code == 202


async def test_it_names_its_cost_has_a_limit_of_its_own_and_counts_in_the_month(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    run = await scored(client, app)
    forecast_id = (await looks(client, run))["forecast_id"]
    path = f"/api/looking-back/forecasts/{forecast_id}/cost"
    cost = (await client.get(path, params={"model": PAID})).json()
    assert (Decimal(cost["usual_usd"]), Decimal(cost["at_most_usd"])) == (
        Decimal("0.20"),
        Decimal("1.00"),
    )
    assert "There is no monthly budget" in cost["refusal"]["text"]
    assert cost["refusal"]["code"] == "no_budget"
    await limit(client, "5")
    assert (await client.get(path, params={"model": PAID})).json()["refusal"] is None

    paid.delay = 0.2
    started = (await press(client, run, PAID)).json()
    await in_flight(paid)
    # Half of its limit is booked for the call, and it may still spend the other half.
    assert await money(client) == (Decimal("0.50"), Decimal("0.50"), Decimal("4.00"))
    shown = (await looks(client, run))["running"]
    assert (shown["id"], shown["status"], shown["cost_known"]) == (started["id"], "running", False)
    await end(app, started["id"])
    assert await money(client) == (Decimal("0.20"), 0, Decimal("4.80"))
    shown = (await looks(client, run))["newest"]
    assert (Decimal(shown["cost_usd"]), shown["cost_known"]) == (Decimal("0.20"), True)


async def test_it_stops_at_its_own_limit(client: AsyncClient, app: FastAPI, paid: Priced) -> None:
    await limit(client, "5")
    run = await scored(client, app)
    paid.cost = None  # So each call counts with all it could cost.
    paid.answer = lambda prompt, number: "no" if number == 1 else explained()
    assert Decimal((await look_back(client, app, run, PAID))["newest"]["cost_usd"]) == 1
    paid.highest = Decimal("0.50")
    paid.answer = answering(NO, "no")
    failed = (await look_back(client, app, run, PAID))["failed"]
    assert len([prompt for prompt in paid.prompts if is_look_back(prompt)]) == 4
    assert (Decimal(failed["cost_usd"]), failed["cost_known"]) == (Decimal("1.00"), False)

    # A price that rises in between does not move the limit.
    async def dearer() -> str:
        paid.highest = Decimal("0.80")
        return "no"

    paid.answer = lambda prompt, number: dearer()
    failed = (await look_back(client, app, run, PAID))["failed"]
    assert failed["error"] == (
        "The limit of $1.00 for this look back is reached: $0.50 is spent and the next call "
        "could cost up to $0.80"
    )


async def test_a_model_whose_one_answer_is_dearer_than_a_run_is_refused(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await limit(client, "50")
    paid.highest = Decimal("2.10")
    refused = await press(client, await scored(client, app), PAID)
    assert "could cost up to $2.10, more than the $2.00" in refused.json()["detail"]
    paid.highest = Decimal("1.50")  # Two answers would cost more than one run may spend.
    assert (await press(client, await scored(client, app, ticker="B"), PAID)).status_code == 202
    assert await ask(app, "SELECT limit_usd FROM look_backs") == 2


async def test_nothing_starts_if_the_price_has_risen_since_it_was_shown(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await limit(client, "50")
    run = await scored(client, app)
    path = f"/api/looking-back/forecasts/{(await looks(client, run))['forecast_id']}"
    seen = (await client.get(f"{path}/cost", params={"model": PAID})).json()["at_most_usd"]
    paid.highest = Decimal("0.60")
    body = {"model": PAID, "at_most_usd": seen}
    refused = await client.post(path, json=body)
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "Nothing has started, because the price has risen: this can now cost up to $1.20, and not "
        "$1.00. Press again if you agree"
    )
    assert await ask(app, "SELECT count(*) FROM look_backs") == 0
    # What the page cannot show is no rise, and a lower price is welcome.
    paid.highest = Decimal("0.500001")
    accepted = await client.post(path, json={**body, "at_most_usd": "1.000001"})
    assert accepted.status_code == 202, accepted.text


async def test_a_short_budget_is_told_in_figures(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await limit(client, "0.40")
    run = await scored(client, app)
    path = f"/api/looking-back/forecasts/{(await looks(client, run))['forecast_id']}/cost"
    refusal = (await client.get(path, params={"model": PAID})).json()["refusal"]
    assert refusal["code"] == "budget_too_low"
    figures = {name: Decimal(value) for name, value in refusal["shortage"].items()}
    assert figures == {"limit_usd": Decimal("0.4"), "left_usd": Decimal("0.4"), "needed_usd": 1}


async def paid_run(client: AsyncClient, event_id: int, budget: str) -> Any:
    body = {
        "lineup_id": await add_lineup(client, "judge", model=PAID),
        "documents": [document()],
        "budget_usd": budget,
        "confirm_unscored": True,
    }
    return await client.post(f"/api/events/{event_id}/runs", json=body)


@pytest.mark.parametrize("repeat", range(3))
async def test_a_paid_run_and_a_look_back_cannot_both_take_the_last_dollar(
    client: AsyncClient, app: FastAPI, paid: Priced, repeat: int
) -> None:
    runs = [await scored(client, app, ticker=f"E{n}") for n in range(3)]
    ahead = await add_event(client, "NEXT")
    await limit(client, "1.50")
    paid.delay = 60  # None of them is through before all have asked.
    answers = await asyncio.gather(
        *(press(client, run, PAID) for run in runs), *(paid_run(client, ahead, "1") for _ in "ab")
    )
    assert sorted(answer.status_code for answer in answers) == [202, 409, 409, 409, 409]
    for answer in answers:
        if answer.status_code == 409:
            assert "Open runs and look backs count" in answer.json()["detail"]
    spent, still_open, left = await money(client)
    assert spent + still_open + left == Decimal("1.50")
    assert left == Decimal("0.50")


async def test_a_start_waits_for_its_turn_and_sees_what_the_one_before_took(
    client: AsyncClient, app: FastAPI
) -> None:
    run = await scored(client, app)
    await limit(client, "1")
    async with app.state.sessions.begin() as session:
        await wait_for_turn(session)
        pressing = asyncio.create_task(press(client, run, PAID))
        await asyncio.sleep(0.3)
        assert not pressing.done()
        await session.execute(text("INSERT INTO budget_limits (limit_usd) VALUES (0.99)"))
    assert (await pressing).status_code == 409


async def test_two_buttons_at_once_start_one(client: AsyncClient, app: FastAPI) -> None:
    run = await scored(client, app)
    app.state.look_backs.tools.providers["fake"].delay = 0.3
    answers = await asyncio.gather(*(press(client, run) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [202, 409, 409, 409]
    said = {a.json()["detail"] for a in answers if a.status_code == 409}
    assert said == {"Somebody has just started to look back on this"}
    assert await ask(app, "SELECT count(*) FROM look_backs") == 1


async def test_what_is_open_when_the_month_changes(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    """As for a run: the call counts where it began, and the money left counts where it is used."""
    await limit(client, "5")
    run = await scored(client, app)
    paid.delay = 60
    number = (await press(client, run, PAID)).json()["id"]
    await in_flight(paid)
    await change(
        app,
        "ALTER TABLE look_back_calls DISABLE TRIGGER look_back_calls_close",
        f"UPDATE look_back_calls SET started_at = {LAST_MONTH}",
        "ALTER TABLE look_back_calls ENABLE ALWAYS TRIGGER look_back_calls_close",
    )
    # The open call can still give its money back, which can then be spent in this month.
    assert await money(client) == (0, Decimal("1.00"), Decimal("4.00"))
    await app.state.look_backs.stop(number)
    assert await money(client) == (0, 0, Decimal("5.00"))


async def test_a_restart_ends_an_open_one_and_books_it_in_full(
    client: AsyncClient, app: FastAPI, settings: Settings, paid: Priced
) -> None:
    await limit(client, "5")
    run = await scored(client, app)
    paid.delay = 60
    number = (await press(client, run, PAID)).json()["id"]
    await in_flight(paid)
    # The second process starts while the first one has not tidied up, as after a crash.
    restarted = create_app(settings, {"openrouter": Priced()})
    async with (
        restarted.router.lifespan_context(restarted),
        AsyncClient(transport=ASGITransport(restarted), base_url="http://localhost") as again,
    ):
        failed = (await looks(again, run))["failed"]
        assert (failed["id"], failed["error"]) == (
            number,
            "The service stopped during this look back",
        )
        assert (Decimal(failed["cost_usd"]), failed["cost_known"]) == (Decimal("0.50"), False)
        assert await money(again) == (Decimal("0.50"), 0, Decimal("4.50"))
        # And it can be asked for again.
        restarted.state.look_backs.tools.providers["openrouter"].answer = answering(NO, explained())
        assert (await look_back(again, restarted, run, PAID))["newest"]["status"] == "done"


async def test_what_comes_after_the_end_is_not_written(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await limit(client, "5")
    run = await scored(client, app)
    paid.delay = 0.2
    number = (await press(client, run, PAID)).json()["id"]
    await in_flight(paid)
    await app.state.look_backs.end_open("Ended from outside")
    await end(app, number)
    after = await looks(client, run)
    assert (after["newest"], after["failed"]["error"]) == (None, "Ended from outside")
    assert await money(client) == (Decimal("0.50"), 0, Decimal("4.50"))


async def test_shutdown_ends_what_is_at_work(settings: Settings, fake: ScriptedFake) -> None:
    app = create_app(settings, {"fake": fake})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        run = await scored(client, app)
        fake.delay = 60
        assert (await press(client, run)).status_code == 202
        await in_flight(fake)
    assert fake.active == 0
    assert await ask(app, "SELECT status FROM look_backs") == "failed"
    assert await ask(app, "SELECT count(*) FROM look_back_calls WHERE cost_usd IS NULL") == 0
    await app.state.sessions.kw["bind"].dispose()


async def refusal(app: FastAPI, statement: str, *, replica: bool) -> str | None:
    async with app.state.sessions() as session:
        if replica:  # A setting that switches ordinary triggers off.
            await session.execute(text("SET session_replication_role = replica"))
            await session.commit()
        try:
            with pytest.raises(DBAPIError) as caught:
                await session.execute(text(statement))
            return error_code(caught.value)
        finally:
            await session.rollback()
            await session.execute(text("RESET session_replication_role"))


@pytest.mark.parametrize("replica", [False, True])
async def test_nobody_changes_a_look_back_that_is_done(
    client: AsyncClient, app: FastAPI, replica: bool
) -> None:
    run = await scored(client, app)
    await look_back(client, app, run)
    await client.put("/api/looking-back/switch", json={"is_on": True, "model": "fake:a"})
    for statement in (
        "UPDATE look_backs SET explanation = 'We were right.'",
        "UPDATE look_backs SET status = 'running', finished_at = NULL",
        "UPDATE look_backs SET cause = cause",
        "DELETE FROM look_backs",
        "TRUNCATE look_backs CASCADE",
        "UPDATE look_back_calls SET cost_usd = 0",
        "DELETE FROM look_back_calls",
        "TRUNCATE look_back_calls",
        "UPDATE look_back_switches SET is_on = false",
        "DELETE FROM look_back_switches",
        "TRUNCATE look_back_switches",
        "TRUNCATE idea_decisions",
    ):
        code = await refusal(app, statement, replica=replica)
        assert code == ROW_NEVER_CHANGES, statement


@pytest.mark.parametrize("replica", [False, True])
async def test_the_database_dates_a_look_back_and_ties_it_to_its_own_result(
    client: AsyncClient, app: FastAPI, replica: bool
) -> None:
    run = await scored(client, app)
    other = await scored(client, app, ticker="B")
    await add_a_result(client, run["event_id"], {**EPS_RESULT, "reported_eps": "2", **CORRECTION})
    insert = """
        INSERT INTO look_backs (forecast_id, result_id, by_itself, model, prompt_version,
            limit_usd, call, later_documents, day_was_over, status, started_at)
        SELECT f.id, r.id, {by_itself}, 'fake:a', 'b1', 0, 'wrong', 0, true, '{status}',
            '2020-01-01'
        FROM forecasts f, results r WHERE f.run_id = {run} AND f.question = '{question}'
        AND r.event_id = {event} ORDER BY r.id LIMIT 1
    """
    good = {
        "run": run["id"],
        "event": run["event_id"],
        "question": "eps_beat",
        "status": "running",
        "by_itself": "true",
    }
    for bad in ({"event": other["event_id"]}, {"question": "beats_index"}, {"status": "done"}):
        code = await refusal(app, insert.format(**{**good, **bad}), replica=replica)
        assert code == NOT_ITS_RESULT, bad
    assert (
        await refusal(
            app,
            "INSERT INTO idea_decisions (look_back_id, decision) VALUES (1, 'dropped')",
            replica=replica,
        )
        == NO_IDEA
    )
    before = datetime.now(UTC)
    await change(app, insert.format(**good))
    began = await ask(app, "SELECT started_at FROM look_backs")
    assert abs((began - before).total_seconds()) < 60
    assert await refusal(app, insert.format(**good), replica=replica) == UNIQUE_VIOLATION
    # Also once it has ended: by itself there is one try for each result.
    await app.state.look_backs.end_open("It failed")
    assert await refusal(app, insert.format(**good), replica=replica) == UNIQUE_VIOLATION
    by_hand = {**good, "by_itself": "false"}
    await change(app, insert.format(**by_hand))
