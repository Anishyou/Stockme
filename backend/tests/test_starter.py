from collections import Counter

from httpx import AsyncClient
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from stockme.api.schemas import CompanyIn
from stockme.models import Country
from stockme.starter import COMPANIES, add_starters


def check_digit_fits(isin: str) -> bool:
    digits = "".join(str(int(character, 36)) for character in isin)
    doubled = [int(d) * (2 if i % 2 else 1) for i, d in enumerate(reversed(digits))]
    return sum(sum(divmod(d, 10)) for d in doubled) % 10 == 0


def test_the_list_is_even_and_would_pass_the_api() -> None:
    assert Counter(country for _, _, country, _ in COMPANIES) == {Country.US: 10, Country.DE: 10}
    for name, ticker, country, isin in COMPANIES:
        CompanyIn(name=name, ticker=ticker, country=country, isin=isin)
        assert isin.startswith(country)
        assert check_digit_fits(isin), name


async def test_adding_twice_keeps_what_is_there(client: AsyncClient, database: URL) -> None:
    same_ticker = {"name": "My SAP", "ticker": "SAP", "country": "DE"}
    same_isin = {"name": "My BASF", "ticker": "BASF", "country": "DE", "isin": "DE000BASF111"}
    for own in (same_ticker, same_isin):
        assert (await client.post("/api/companies", json=own)).status_code == 201

    engine = create_async_engine(database)
    try:
        assert len(await add_starters(engine)) == 18
        assert await add_starters(engine) == []
    finally:
        await engine.dispose()

    companies = (await client.get("/api/companies")).json()
    assert len(companies) == 20
    names = {c["name"] for c in companies}
    assert {"My SAP", "My BASF"} <= names
    assert not {"SAP", "BASF"} & names
