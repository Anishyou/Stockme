from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL, create_engine

from stockme import models  # noqa: F401
from stockme.config import Settings
from stockme.db import Base
from stockme.main import create_app


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_reports_a_missing_database() -> None:
    dead = Settings(database_url=SecretStr("postgresql+psycopg://x:secret@127.0.0.1:1/x"))
    transport = ASGITransport(create_app(dead))
    async with AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/api/health")
    assert response.status_code == 503
    assert "secret" not in response.text


async def test_unknown_host_is_refused(client: AsyncClient) -> None:
    response = await client.get("/api/companies", headers={"host": "evil.example"})
    assert response.status_code == 400


async def test_other_websites_cannot_write(client: AsyncClient) -> None:
    preflight = {"access-control-request-method": "POST"}
    other = await client.options(
        "/api/companies", headers={"origin": "https://evil.example", **preflight}
    )
    own = await client.options(
        "/api/companies", headers={"origin": "http://localhost:5173", **preflight}
    )
    assert "access-control-allow-origin" not in other.headers
    assert own.headers["access-control-allow-origin"] == "http://localhost:5173"
    # Without a preflight, a browser can only send simple content types.
    simple = await client.post(
        "/api/companies",
        content='{"name":"X","ticker":"X","country":"US"}',
        headers={"content-type": "text/plain", "origin": "https://evil.example"},
    )
    assert simple.status_code == 422


def test_migrations_match_the_models(database: URL) -> None:
    engine = create_engine(database)
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert differences == []


def test_password_with_special_characters_survives() -> None:
    url = Settings(database_url=None, db_password=SecretStr("p@ss:/w%rd")).sqlalchemy_url()
    assert url.password == "p@ss:/w%rd"
