"""What the connectors for EODHD share: how to reach it, its symbols and the daily calls."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from stockme.config import Settings
from stockme.models import Company, Country
from stockme.sources.allowance import Share
from stockme.sources.base import filled
from stockme.sources.client import Http, Site

HOST = "eodhd.com"
NEEDS = "EODHD_API_KEY"
# Seconds. It allows 1,000 requests a minute.
PAUSE = 0.1


@dataclass(frozen=True)
class Market:
    exchange: str
    currency: str
    index: str  # EODHD's symbol for the home index.
    zone: ZoneInfo
    # From when on the closes of a day are final. EODHD has them 15 minutes after the close
    # in New York at 16:00, and up to three hours after the one of Xetra at 17:30.
    final_at: time

    def last_finished_day(self, now: datetime) -> date:
        """Not necessarily one with trading."""
        local = now.astimezone(self.zone)
        return local.date() - timedelta(days=local.time() < self.final_at)


MARKETS = {
    Country.US: Market("US", "USD", "GSPC.INDX", ZoneInfo("America/New_York"), time(18)),
    Country.DE: Market("XETRA", "EUR", "GDAXI.INDX", ZoneInfo("Europe/Berlin"), time(21)),
}


def symbol_for(company: Company) -> str:
    """Such as SAP.XETRA or BRK-B.US: EODHD allows one dot only, before the exchange."""
    country = Country(company.country)
    ticker = company.ticker.removesuffix(".DE") if country is Country.DE else company.ticker
    return f"{ticker.replace('.', '-')}.{MARKETS[country].exchange}"


# EODHD files nearly all news of these under their listing in New York, seen with a real key on
# 24 December 2026. The other German companies have theirs under XETRA, and prices always do.
NEWS_SYMBOLS = {"SAP.XETRA": "SAP.US", "DBK.XETRA": "DB.US"}


def news_symbol_for(company: Company) -> str:
    symbol = symbol_for(company)
    return NEWS_SYMBOLS.get(symbol, symbol)


def open_site(settings: Settings, http: Http) -> Site | None:
    key = filled(settings.eodhd_api_key)
    if key is None:
        return None
    # Its documentation names no other way than the address. Once: every request can count.
    return http.only({HOST: PAUSE}, key_in_address={"api_token": key}, once=True)


def price_share(settings: Settings) -> Share:
    """Half of the calls, but the only one if there is only one."""
    calls = settings.eodhd_daily_calls
    return Share("eodhd", "prices", max(calls // 2, min(calls, 1)))


def news_share(settings: Settings) -> Share:
    prices = price_share(settings).calls_per_day
    return Share("eodhd", "news", settings.eodhd_daily_calls - prices)
