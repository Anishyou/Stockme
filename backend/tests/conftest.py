"""Every test gets its own database, copied from one that ran the migrations."""

import os
import socket
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any, NoReturn

import httpx
import httpx2
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL, create_engine, event, make_url, text

from stockme.config import Settings
from stockme.main import create_app
from tests.helpers import ScriptedFake

BACKEND = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever a test forgets to replace fails instead of reaching the internet.

    The two libraries say which host it was. Below them, no socket of Python can connect at all,
    also not to a proxy on this machine. Only the database is reached, by a library in C.
    """

    def refuse(_: object, request: httpx.Request | httpx2.Request) -> NoReturn:
        raise AssertionError(f"A test tried to reach {request.url.host}")

    def refuse_socket(_: socket.socket, address: object) -> NoReturn:
        raise AssertionError(f"A test tried to connect to {address}")

    for library in (httpx, httpx2):
        monkeypatch.setattr(library.AsyncHTTPTransport, "handle_async_request", refuse)
        monkeypatch.setattr(library.HTTPTransport, "handle_request", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse_socket)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_socket)


def run_on_server(server: URL, statement: str) -> None:
    engine = create_engine(server, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(statement))
    engine.dispose()


def migrate(database: URL, revision: str = "head") -> None:
    config = Config(BACKEND / "alembic.ini")
    config.attributes.update(url=database, configure_logger=False)
    command.upgrade(config, revision)


@pytest.fixture(scope="session")
def server() -> URL:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.exit("Set TEST_DATABASE_URL to a Postgres server, see CLAUDE.md", returncode=2)
    return make_url(url)


@pytest.fixture(scope="session")
def template(server: URL) -> Iterator[str]:
    name = f"stockme_template_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name}")
    migrate(server.set(database=name))
    yield name
    run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def database(server: URL, template: str) -> Iterator[URL]:
    name = f"stockme_test_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name} TEMPLATE {template}")
    yield server.set(database=name)
    run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def settings(database: URL) -> Settings:
    return Settings(
        database_url=SecretStr(database.render_as_string(hide_password=False)),
        collect_daily=False,
        save_market_prices=False,
    )


@pytest.fixture
def fake() -> ScriptedFake:
    return ScriptedFake()


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake})
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
def queries(app: FastAPI) -> Iterator[list[str]]:
    """Everything that is read from the database from here on."""
    seen: list[str] = []
    engine = app.state.sessions.kw["bind"].sync_engine

    def note(_: Any, __: Any, statement: str, *___: Any) -> None:
        if "FROM" in statement:
            seen.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    yield seen
    event.remove(engine, "before_cursor_execute", note)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client:
        yield client
