"""Saving the market's price beside a locked forecast. A provider that is not free
stands in for OpenRouter, because nobody asks for the price of a mere test run."""

import ast
import asyncio
import inspect
import json
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from stockme import forecasting
from stockme.api import runs
from stockme.api.schemas import LineupAgentIn, LineupIn
from stockme.config import Settings
from stockme.db import (
    LOCK_TOO_LONG_AGO,
    NO_SUCH_FORECAST,
    ROW_NEVER_CHANGES,
    SessionFactory,
    error_code,
)
from stockme.forecasting.plan import Plan
from stockme.main import create_app
from stockme.markets import prices
from stockme.sources import Http
from tests.helpers import ALL_ROLES, PaidFake, ScriptedFake, document
from tests.test_market_matching import changed
from tests.test_runs import outage

PAID = "openrouter:vendor/model"
REPORT_AT = (datetime.now(UTC) + timedelta(days=20)).replace(microsecond=0)


class Market:
    """Polymarket, as far as we use it. `answer` may take over, also with an error."""

    def __init__(self) -> None:
        self.events = changed(event={"endDate": f"{REPORT_AT:%Y-%m-%dT%H:%M:%SZ}"})
        self.answer: Callable[[], Any] = lambda: None
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answer()
        if asyncio.iscoroutine(answer):
            answer = await answer
        return answer or httpx.Response(200, json={"events": self.events})


@pytest.fixture
def market() -> Market:
    return Market()


@pytest.fixture
def paid() -> PaidFake:
    return PaidFake()


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: PaidFake, market: Market
) -> AsyncIterator[FastAPI]:
    settings = settings.model_copy(update={"save_market_prices": True})
    http = Http(httpx.MockTransport(market), pauses=(0.0, 0.0))
    app = create_app(settings, {"fake": fake, "openrouter": paid}, http)
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


async def add_nvidia(client: AsyncClient, **changes: Any) -> int:
    company = {"name": "Nvidia", "ticker": "NVDA", "country": changes.pop("country", "US")}
    company_id = (await client.post("/api/companies", json=company)).json()["id"]
    body = {
        "period": "2026-Q4",
        "report_at": REPORT_AT.isoformat(),
        "eps_estimate": "2.9400",
        "eps_basis": "adjusted",
        "currency": "USD",
        **changes,
    }
    response = await client.post(f"/api/companies/{company_id}/events", json=body)
    assert response.status_code == 201, response.text
    event_id: int = response.json()["id"]
    return event_id


async def start(
    client: AsyncClient,
    event_id: int,
    *roles: str,
    model: str = PAID,
    first: str | None = None,
    **changes: Any,
) -> int:
    """`first` is the model of the first agent, if it is another one."""
    assert (await client.put("/api/budget", json={"limit_usd": "100"})).status_code == 200
    agents = [{"role": role, "model": model} for role in roles or ("judge",)]
    agents[0]["model"] = first or model
    lineup = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    body = {"lineup_id": lineup.json()["id"], "documents": [document()], **changes}
    response = await client.post(f"/api/events/{event_id}/runs", json=body)
    assert response.status_code == 202, response.text
    run_id: int = response.json()["id"]
    return run_id


async def show(client: AsyncClient, run_id: int) -> dict[str, Any]:
    run: dict[str, Any] = (await client.get(f"/api/runs/{run_id}")).json()
    return run


async def finished(client: AsyncClient, app: FastAPI, run_id: int) -> dict[str, Any]:
    await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    return await show(client, run_id)


async def until(ready: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not ready():  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.005)


def without_market(run: dict[str, Any]) -> dict[str, Any]:
    forecasts = [{k: v for k, v in f.items() if k != "market"} for f in run["forecasts"]]
    return {**run, "forecasts": forecasts}


async def rows(sessions: SessionFactory) -> int:
    async with sessions() as session:
        return (await session.scalars(text("SELECT count(*) FROM market_prices"))).one()


async def test_the_price_is_asked_after_the_lock_and_shown_beside_the_forecast(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, market: Market
) -> None:
    committed: list[Any] = []

    async def look() -> None:
        # Another session only sees what is committed.
        async with sessions() as session:
            query = "SELECT r.status, count(*) FROM runs r JOIN forecasts f ON f.run_id = r.id"
            committed.extend(await session.execute(text(f"{query} GROUP BY r.status")))

    market.answer = look
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    assert [tuple(row) for row in committed] == [("done", 2)]
    assert len(market.requests) == 1

    eps, index = run["forecasts"]
    assert index["market"] is None
    fetched_at = datetime.fromisoformat(eps["market"].pop("fetched_at"))
    assert timedelta(0) < fetched_at - datetime.fromisoformat(eps["locked_at"]) < timedelta(0, 10)
    assert eps["market"] == {
        "status": "saved",
        "price": "0.765000",
        "bid": "0.750000",
        "ask": "0.780000",
        "volume": "2460.637843",
        "liquidity": "4004.634311",
        "thin": False,
        "url": "https://polymarket.com/event/will-nvidia-nvda-beat-q4-fy2027-quarterly-earnings",
        "question": "Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?",
        "eps": "2.9400",
        "eps_basis": "adjusted",
    }


async def test_the_run_is_done_while_the_market_still_thinks(
    client: AsyncClient, app: FastAPI, paid: PaidFake, market: Market
) -> None:
    go_on = asyncio.Event()

    async def wait() -> None:
        await go_on.wait()

    market.answer = wait
    paid.delay = 0.3
    run_id = await start(client, await add_nvidia(client))
    await until(lambda: paid.active > 0)
    working = await show(client, run_id)
    assert (working["status"], working["forecasts"]) == ("running", [])

    await until(lambda: len(market.requests) > 0)
    waiting = await show(client, run_id)
    assert waiting["status"] == "done"
    assert waiting["forecasts"][0]["market"]["status"] == "fetching"
    # Too late to cancel, and trying does not stop the price either.
    assert (await client.post(f"/api/runs/{run_id}/cancel")).status_code == 409

    go_on.set()
    after = await finished(client, app, run_id)
    assert after["forecasts"][0]["market"]["status"] == "saved"
    assert without_market(after) == without_market(waiting)


def fail(error: Exception) -> Callable[[], Any]:
    def answer() -> None:
        raise error

    return answer


@pytest.mark.parametrize(
    "answer",
    [
        fail(httpx.ConnectError("no way through")),
        fail(ZeroDivisionError("a secret detail")),
        lambda: httpx.Response(500),
        lambda: httpx.Response(422, json={"error": "wrong value"}),
        lambda: httpx.Response(302, headers={"location": "https://example.com/"}),
        lambda: httpx.Response(200, text="<html>"),
        lambda: httpx.Response(200, json=[]),
        lambda: httpx.Response(200, json={"error": "gzip_required"}),
        lambda: httpx.Response(200, json={"events": ["?"]}),
        lambda: asyncio.sleep(60),
    ],
)
async def test_a_failure_leaves_the_forecast_and_a_visible_gap(
    client: AsyncClient,
    app: FastAPI,
    market: Market,
    answer: Callable[[], Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    app.state.prices.time_limit = 0.5
    market.answer = answer
    started = time.monotonic()
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    assert time.monotonic() - started < 5
    assert (run["status"], run["error"], len(run["forecasts"])) == ("done", None, 2)
    shown = run["forecasts"][0]["market"]
    assert (shown["status"], shown["price"], shown["thin"]) == ("failed", None, None)
    assert "market price for run" in caplog.text
    assert "secret detail" not in caplog.text


@pytest.mark.parametrize(
    ("event", "status", "requests"),
    [
        ({"eps_estimate": "2.9500"}, "other_question", 1),
        ({"eps_basis": "gaap"}, "other_question", 1),
        ({"country": "DE"}, "not_covered", 0),
        ({"currency": "EUR"}, "not_covered", 0),
        ({"period": "2026-FY"}, "not_covered", 0),
    ],
)
async def test_the_reason_for_a_gap_is_kept(
    client: AsyncClient,
    app: FastAPI,
    market: Market,
    event: dict[str, str],
    status: str,
    requests: int,
) -> None:
    run = await finished(client, app, await start(client, await add_nvidia(client, **event)))
    shown = run["forecasts"][0]["market"]
    assert (shown["status"], shown["price"]) == (status, None)
    assert shown["fetched_at"]
    assert (shown["url"] is not None) is (status == "other_question")
    assert len(market.requests) == requests


async def test_a_figure_too_large_for_the_table_is_still_a_reason(
    client: AsyncClient, app: FastAPI, market: Market
) -> None:
    entry = market.events[0]["markets"][0]
    entry["description"] = entry["description"].replace("$2.94", f"${'9' * 14}")
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    assert run["forecasts"][0]["market"]["status"] == "other_question"


async def test_a_market_that_expected_the_report_before_the_lock_does_not_count(
    client: AsyncClient, app: FastAPI, market: Market
) -> None:
    """It may know the result. The time of the lock has to reach the comparison for this."""
    now = datetime.now(UTC)
    market.events[0]["endDate"] = f"{now - timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}"
    event_id = await add_nvidia(client, report_at=(now + timedelta(days=5)).isoformat())
    run = await finished(client, app, await start(client, event_id))
    shown = run["forecasts"][0]["market"]
    assert (shown["status"], shown["price"]) == ("closed", None)


async def test_the_report_time_is_the_one_at_the_lock(
    client: AsyncClient, app: FastAPI, paid: PaidFake, market: Market
) -> None:
    event_id = await add_nvidia(client)
    later = REPORT_AT + timedelta(days=40)

    async def move() -> None:
        moved = {"report_at": later.isoformat()}
        assert (await client.patch(f"/api/events/{event_id}", json=moved)).status_code == 200

    paid.answer = lambda _, __: move()
    market.events[0]["endDate"] = f"{later:%Y-%m-%dT%H:%M:%SZ}"
    run = await finished(client, app, await start(client, event_id))
    assert run["forecasts"][0]["market"]["status"] == "saved"
    earliest = market.requests[0].url.params["end_date_min"]
    assert datetime.fromisoformat(earliest) == later - timedelta(days=14)


@pytest.mark.parametrize(("first", "others"), [("fake:steady", PAID), (PAID, "fake:steady")])
async def test_one_paid_model_is_enough(
    client: AsyncClient, app: FastAPI, first: str, others: str
) -> None:
    event_id = await add_nvidia(client)
    run_id = await start(client, event_id, "news", "judge", first=first, model=others)
    run = await finished(client, app, run_id)
    assert run["forecasts"][0]["market"]["status"] == "saved"


async def test_whether_a_run_still_works_is_asked_before_reading(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    order: list[str] = []
    read, is_working = runs.read_run, app.state.runner.is_working

    async def note_read(*given: Any, **named: Any) -> Any:
        order.append("read")
        return await read(*given, **named)

    def note_asked(run_id: int) -> bool:
        order.append("asked")
        return bool(is_working(run_id))

    monkeypatch.setattr(runs, "read_run", note_read)
    monkeypatch.setattr(app.state.runner, "is_working", note_asked)
    assert await show(client, run["id"]) == run
    # The other way round, a price saved in between would look as if nobody had asked.
    assert order == ["asked", "read"]


@pytest.mark.parametrize("table", ["forecasts", "market_prices"])  # The reading, the writing.
async def test_a_database_that_does_not_answer_is_given_up(
    client: AsyncClient,
    app: FastAPI,
    sessions: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    table: str,
) -> None:
    assert prices.DATABASE_LIMIT <= 5
    monkeypatch.setattr(prices, "DATABASE_LIMIT", 0.2)
    kept: list[Plan] = []

    async def keep(plan: Plan) -> None:
        kept.append(plan)

    monkeypatch.setattr(app.state.runner, "_after_lock", keep)
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    async with sessions.begin() as session:
        await session.execute(text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
        async with asyncio.timeout(3):
            await app.state.prices.save(kept[0])
    assert "may not be stored" in caplog.text
    assert await rows(sessions) == 0
    assert await show(client, run["id"]) == run


async def test_nobody_is_asked_without_a_forecast_that_counts(
    client: AsyncClient,
    app: FastAPI,
    sessions: SessionFactory,
    settings: Settings,
    paid: PaidFake,
    market: Market,
) -> None:
    event_id = await add_nvidia(client)
    # Lineups of free models are only tests.
    free = await finished(client, app, await start(client, event_id, model="fake:steady"))
    assert free["forecasts"][0]["market"]["status"] == "not_asked"

    paid.answer = lambda _, __: "not an answer"
    failed = await finished(client, app, await start(client, event_id))
    assert failed["status"] == "failed"

    paid.answer = lambda _, __: None
    paid.delay = 60
    run_id = await start(client, event_id)
    await until(lambda: paid.active > 0)
    assert (await client.post(f"/api/runs/{run_id}/cancel")).json()["status"] == "cancelled"
    paid.delay = 0

    # Without an estimate, the only question is the one about the index.
    await client.patch(f"/api/events/{event_id}", json={"eps_estimate": None})
    run = await finished(client, app, await start(client, event_id))
    assert [f["market"] for f in run["forecasts"]] == [None]

    # And with the switch off, which is how the settings start.
    assert Settings.model_fields["save_market_prices"].default is False
    await client.patch(f"/api/events/{event_id}", json={"eps_estimate": "2.94"})
    off = create_app(settings, {"openrouter": paid}, Http(httpx.MockTransport(market)))
    async with off.router.lifespan_context(off):
        run = await finished(client, off, await start_on(off, client, event_id))
        assert run["forecasts"][0]["market"]["status"] == "not_asked"

    assert market.requests == []
    assert await rows(sessions) == 0


async def start_on(app: FastAPI, client: AsyncClient, event_id: int) -> int:
    lineup_id = (await client.get("/api/lineups")).json()[0]["id"]
    transport = httpx.ASGITransport(app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as other:
        body = {"lineup_id": lineup_id, "documents": [document()]}
        response = await other.post(f"/api/events/{event_id}/runs", json=body)
        assert response.status_code == 202, response.text
        run_id: int = response.json()["id"]
        return run_id


async def test_shutdown_does_not_wait_for_the_market(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, market: Market
) -> None:
    market.answer = lambda: asyncio.sleep(60)
    run_id = await start(client, await add_nvidia(client))
    await until(lambda: len(market.requests) > 0)
    before = await show(client, run_id)
    async with asyncio.timeout(3):
        await app.state.runner.close()
    after = await show(client, run_id)
    assert after["status"] == "done"
    assert after["forecasts"][0]["market"]["status"] == "not_asked"
    assert without_market(after) == without_market(before)
    assert await rows(sessions) == 0


async def test_a_database_that_goes_away_leaves_the_forecast(
    client: AsyncClient, app: FastAPI, market: Market, server: URL, database: URL
) -> None:
    waiting, go_on = asyncio.Event(), asyncio.Event()

    async def wait() -> None:
        waiting.set()
        await go_on.wait()

    market.answer = wait
    run_id = await start(client, await add_nvidia(client))
    await asyncio.wait_for(waiting.wait(), 10)
    before = await show(client, run_id)
    async with outage(server, database):
        go_on.set()
        await asyncio.sleep(0.5)
    after = await finished(client, app, run_id)
    assert (after["status"], after["error"]) == ("done", None)
    assert after["forecasts"][0]["market"]["status"] == "not_asked"
    assert without_market(after) == without_market(before)


async def test_no_agent_ever_sees_a_price(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, paid: PaidFake, market: Market
) -> None:
    # Figures that nothing else in a prompt could contain by chance.
    figures = {
        "outcomePrices": '["0.432198", "0.567802"]',
        "bestBid": 0.428765,
        "bestAsk": 0.435567,
        "volume": "87654.21",
        "liquidity": "76543.12",
    }
    market.events[0]["markets"][0].update(figures)
    event_id = await add_nvidia(client)
    first = await finished(client, app, await start(client, event_id, *ALL_ROLES))
    assert first["forecasts"][0]["market"]["price"] == "0.432198"

    paid.prompts.clear()
    again = await start(client, event_id, *ALL_ROLES, confirm_unscored=True)
    second = await finished(client, app, again)
    assert second["status"] == "done"
    assert len(paid.prompts) == len(ALL_ROLES)

    traces = [
        "0.432198",
        "0.428765",
        "0.435567",
        "87654.2",
        "76543.1",
        "polymarket",
        "will nvidia (nvda) beat",
    ]
    read = [f"{prompt.system}\n{prompt.user}\n{prompt.schema}" for prompt in paid.prompts]
    kept = [json.dumps({**run, "forecasts": []}) for run in (first, second)]
    kept += [f["statement"] for run in (first, second) for f in run["forecasts"]]
    async with sessions() as session:
        for table in ("run_documents", "run_agents", "agent_calls", "source_documents"):
            kept += list(await session.scalars(text(f"SELECT t::text FROM {table} t")))
    for seen in (*read, *kept):
        for trace in traces:
            assert trace not in seen.lower()


def test_the_part_that_talks_to_agents_does_not_know_of_markets() -> None:
    """What cannot be imported cannot slip into a prompt with a later change."""
    package = Path(inspect.getfile(forecasting)).parent
    sources = package.parent / "sources"
    for path in (*package.glob("*.py"), *sources.glob("*.py")):
        code = path.read_text()
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [alias.name for alias in node.names]
                module = getattr(node, "module", None) or ""
                assert "markets" not in " ".join([module, *names]), path
        assert "market_prices" not in code and "MarketPrice" not in code, path


APP = Path(inspect.getfile(forecasting)).parent.parent


def imported(path: Path, app: Path = APP) -> dict[Path, set[str]]:
    """The files of this app that one of them imports, wherever in it, and the names it takes."""
    found: dict[Path, set[str]] = {}
    package = path.relative_to(app.parent).parent.parts
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom):
            # One dot is the package of this file, and each further one goes a step up.
            above = package[: len(package) + 1 - node.level] if node.level else ()
            module = ".".join([*above, *([node.module] if node.module else [])])
            taken = {module: {alias.name for alias in node.names}}
            taken |= {f"{module}.{alias.name}": set() for alias in node.names}
        elif isinstance(node, ast.Import):
            taken = {alias.name: {"*"} for alias in node.names}
        else:
            continue
        for name, names in taken.items():
            place = app.parent / name.replace(".", "/")
            for file in (place / "__init__.py", place.with_suffix(".py")):
                if file.exists():
                    found.setdefault(file, set()).update(names)
    return found


def reached_from(*parts: str, not_through: Path | None = None, app: Path = APP) -> set[Path]:
    reached = {path for part in parts for path in (app / part).glob("**/*.py")}
    ahead = set(reached)
    while ahead:
        ahead = {other for path in ahead for other in imported(path, app)} - reached
        reached |= ahead
        ahead -= {not_through}
    return reached


def beyond(reached: set[Path]) -> list[Path]:
    return [path for path in reached if {APP / "markets", APP / "lab"} & set(path.parents)]


def test_nothing_that_works_for_agents_leads_to_a_market_or_to_the_lab() -> None:
    """Not even by way of another module. The Lab reads the saved prices to score them."""
    reached = reached_from("forecasting", "sources", "questions", "providers")
    assert len(reached) > 30
    assert APP / "models.py" in reached  # It does follow imports.
    assert beyond(reached) == []


def test_the_chat_leads_there_only_by_the_shapes_of_the_api() -> None:
    """It takes the shape of a lineup from the file with all shapes, and the one of a saved price
    is in there too. Those three names have nothing of it, and there is no other way."""
    shapes = APP / "api" / "schemas.py"
    reached = reached_from("chat", not_through=shapes)
    assert APP / "chat" / "desk.py" in reached
    assert beyond(reached) == []
    taken = {name for path in reached - {shapes} for name in imported(path).get(shapes, ())}
    assert taken == {"LineupIn", "LineupAgentIn", "Model"}
    for shape in (LineupIn, LineupAgentIn):
        assert "market" not in json.dumps(shape.model_json_schema()).lower()


def test_the_imports_are_followed_however_they_are_written(tmp_path: Path) -> None:
    app = tmp_path / "stockme"
    files = {
        "forecasting/a.py": "def later():\n    from . import b",
        "forecasting/b.py": "from .deep.c import x",
        "forecasting/deep/c.py": "from ...helpers import y",
        "helpers.py": "import stockme.markets",
        "markets/__init__.py": "",
    }
    for name, code in files.items():
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        (app / name).write_text(code)
    assert reached_from("forecasting", app=app) == {app / name for name in files}


INSERT = "INSERT INTO market_prices (forecast_id, {columns}) VALUES ({forecast}, {values})"
EPS_FORECAST = "(SELECT max(id) FROM forecasts WHERE question = 'eps_beat')"


def insert(forecast: str = EPS_FORECAST, **changes: str) -> str:
    row = {
        "status": "'saved'",
        "price": "0.5",
        "bid": "0.4",
        "ask": "0.6",
        "volume": "1",
        "liquidity": "1",
        "url": "'https://example.com'",
        "question": "'?'",
        "eps": "1",
        "eps_basis": "'gaap'",
        **changes,
    }
    return INSERT.format(forecast=forecast, columns=", ".join(row), values=", ".join(row.values()))


async def refusal(sessions: SessionFactory, statement: str, replica: bool = False) -> str | None:
    async with sessions() as session:
        if replica:  # A setting that switches ordinary triggers off.
            await session.execute(text("SET LOCAL session_replication_role = replica"))
        with pytest.raises(DBAPIError) as caught:
            await session.execute(text(statement))
        return error_code(caught.value)


@pytest.mark.parametrize("replica", [False, True])
async def test_a_saved_price_never_changes(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, replica: bool
) -> None:
    run = await finished(client, app, await start(client, await add_nvidia(client)))
    for statement in (
        "UPDATE market_prices SET price = 0.9",
        "UPDATE market_prices SET fetched_at = now()",
        "DELETE FROM market_prices",
        "TRUNCATE market_prices",
        "TRUNCATE forecasts CASCADE",
        f"{insert()} ON CONFLICT (forecast_id) DO UPDATE SET price = 0.9",
    ):
        assert await refusal(sessions, statement, replica) == ROW_NEVER_CHANGES, statement
    assert await refusal(sessions, insert(), replica) == "23505"  # One for each forecast.
    assert await show(client, run["id"]) == run


async def test_what_the_database_refuses_to_store(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    # A lineup of free models, so that nothing is stored yet.
    run_id = await start(client, await add_nvidia(client), model="fake:steady")
    await finished(client, app, run_id)

    index = "(SELECT id FROM forecasts WHERE question = 'beats_index')"
    for replica in (False, True):
        assert await refusal(sessions, insert("999"), replica) == NO_SUCH_FORECAST
        assert await refusal(sessions, insert(index), replica) == NO_SUCH_FORECAST
    for wrong in (
        {"price": "'NaN'"},
        {"bid": "'NaN'"},
        {"ask": "'NaN'"},
        {"volume": "'NaN'"},
        {"liquidity": "'NaN'"},
        {"eps": "'NaN'"},
        {"volume": "'NaN'", "bid": "NULL", "liquidity": "NULL"},
        {"price": "1.01"},
        {"price": "-0.01"},
        {"price": "NULL"},
        {"url": "NULL"},
        {"eps": "NULL"},
        {"status": "'closed'"},  # A gap that has a price after all.
        {"status": "'other'"},
        {"eps_basis": "'other'"},
    ):
        assert await refusal(sessions, insert(**wrong)) == "23514", wrong

    # Only the owner of the tables can do this. It stands in for waiting.
    async def lock(moved: str) -> None:
        async with sessions.begin() as session:
            await session.execute(text("ALTER TABLE forecasts DISABLE TRIGGER USER"))
            await session.execute(text(f"UPDATE forecasts SET {moved}"))

    await lock("locked_at = locked_at - interval '6 minutes'")
    assert await refusal(sessions, insert()) == LOCK_TOO_LONG_AGO
    await lock("locked_at = clock_timestamp(), report_at = clock_timestamp()")
    assert await refusal(sessions, insert()) == LOCK_TOO_LONG_AGO

    await lock("report_at = clock_timestamp() + interval '1 day'")
    forged = insert(fetched_at="'2020-01-01'")
    async with sessions.begin() as session:
        await session.execute(text(forged))
        old = "SELECT count(*) FROM market_prices WHERE fetched_at < now() - interval '1 minute'"
        assert await session.scalar(text(old)) == 0
    shown = (await show(client, run_id))["forecasts"][0]["market"]
    assert (Decimal(shown["price"]), shown["thin"]) == (Decimal("0.5"), True)
