"""Adds the 20 companies of stage 1: uv run python -m stockme.starter

Each US company has a German one from the same sector, see docs/specs/009-companies.md.
"""

import asyncio

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from stockme.config import get_settings
from stockme.models import Company, Country

COMPANIES = (
    ("Microsoft", "MSFT", Country.US, "US5949181045"),
    ("SAP", "SAP", Country.DE, "DE0007164600"),
    ("United Parcel Service", "UPS", Country.US, "US9113121068"),
    ("DHL", "DHL", Country.DE, "DE0005552004"),
    ("General Motors", "GM", Country.US, "US37045V1008"),
    ("Mercedes-Benz Group", "MBG", Country.DE, "DE0007100000"),
    ("Texas Instruments", "TXN", Country.US, "US8825081040"),
    ("Infineon", "IFX", Country.DE, "DE0006231004"),
    ("Dow", "DOW", Country.US, "US2605571031"),
    ("BASF", "BAS", Country.DE, "DE000BASF111"),
    ("Pfizer", "PFE", Country.US, "US7170811035"),
    ("Bayer", "BAYN", Country.DE, "DE000BAY0017"),
    ("Verizon", "VZ", Country.US, "US92343V1044"),
    ("Deutsche Telekom", "DTE", Country.DE, "DE0005557508"),
    ("Travelers", "TRV", Country.US, "US89417E1091"),
    ("Allianz", "ALV", Country.DE, "DE0008404005"),
    ("JPMorgan Chase", "JPM", Country.US, "US46625H1005"),
    ("Deutsche Bank", "DBK", Country.DE, "DE0005140008"),
    ("Columbia Sportswear", "COLM", Country.US, "US1985161066"),
    ("adidas", "ADS", Country.DE, "DE000A1EWWW0"),
)


async def add_starters(engine: AsyncEngine) -> list[str]:
    """Returns the names that were added. What is already there stays as it is."""
    rows = [
        {"name": name, "ticker": ticker, "country": country, "isin": isin}
        for name, ticker, country, isin in COMPANIES
    ]
    statement = insert(Company).values(rows).on_conflict_do_nothing().returning(Company.name)
    async with engine.begin() as connection:
        return list(await connection.scalars(statement))


async def main() -> None:
    engine = create_async_engine(get_settings().sqlalchemy_url())
    try:
        added = await add_starters(engine)
    finally:
        await engine.dispose()
    known = len(COMPANIES) - len(added)
    print(f"Added {len(added)}: {', '.join(added) or 'nothing'}. Already there: {known}")


if __name__ == "__main__":
    asyncio.run(main())
