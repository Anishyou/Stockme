import asyncio
import logging
import traceback
from dataclasses import asdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from stockme.db import SessionFactory
from stockme.forecasting.plan import Plan, PriceCase
from stockme.markets.answers import Found
from stockme.markets.close_markets import AskedClose
from stockme.markets.models import MarketPrice, MarketStatus
from stockme.markets.polymarket import Asked, Polymarket
from stockme.models import Forecast, Question
from stockme.providers import Providers, split_model
from stockme.sources import SourceError

log = logging.getLogger(__name__)

TIME_LIMIT = 10.0  # For the market's answer, further tries included.
DATABASE_LIMIT = 5.0  # For each of the two short visits to the database.

# Below these, or with a wider gap between the best offers, a price means little.
# The reasons are in docs/specs/014-market-prices.md.
THIN_VOLUME = Decimal(1000)
THIN_LIQUIDITY = Decimal(500)
WIDE_SPREAD = Decimal("0.10")


def is_thin(price: MarketPrice) -> bool:
    """What the market does not say counts against it."""
    return (
        price.volume is None
        or price.volume < THIN_VOLUME
        or price.liquidity is None
        or price.liquidity < THIN_LIQUIDITY
        or price.bid is None
        or price.ask is None
        or price.ask - price.bid > WIDE_SPREAD
    )


class PriceSaver:
    def __init__(
        self, sessions: SessionFactory, polymarket: Polymarket, providers: Providers
    ) -> None:
        self.time_limit = TIME_LIMIT
        self._sessions = sessions
        self._polymarket = polymarket
        self._providers = providers

    async def save(self, plan: Plan) -> None:
        """For a run whose forecasts are locked and committed.

        Never fails, because the forecast must not depend on it. If the database is
        away, nothing is stored, and the forecast shows that nobody has asked. If the
        connection freezes, this can last as long as that does.
        """
        # Runs of free models are only tests. Nobody compares them with anything.
        if all(self._providers[split_model(agent.model)[0]].free for agent in plan.agents):
            return
        try:
            async with asyncio.timeout(DATABASE_LIMIT):
                forecast = await self._read_forecast(plan.run_id)
            if forecast is None:  # Without an estimate, nobody was asked about EPS.
                return
            # No session is open while this waits for the network.
            found = await self._ask(forecast, plan)
            async with asyncio.timeout(DATABASE_LIMIT), self._sessions.begin() as session:
                session.add(MarketPrice(forecast_id=forecast.id, **asdict(found)))
                # Written here, because the time limit cannot interrupt a commit.
                await session.flush()
        except (SQLAlchemyError, OSError) as problem:  # A timeout is an OSError as well.
            name = type(problem).__name__
            # The commit may have come through before its confirmation was lost.
            log.warning("The market price for run %s may not be stored (%s)", plan.run_id, name)
        except Exception as fault:
            _log_without_message(plan.run_id, fault)

    async def _read_forecast(self, run_id: int) -> Forecast | None:
        async with self._sessions() as session:
            found: Forecast | None = await session.scalar(
                select(Forecast).where(
                    Forecast.run_id == run_id,
                    Forecast.question.in_([Question.EPS_BEAT, Question.CLOSES_ABOVE]),
                )
            )
        return found

    async def _ask(self, forecast: Forecast, plan: Plan) -> Found:
        try:
            async with asyncio.timeout(self.time_limit):
                return await self._look_up(forecast, plan)
        except SourceError as problem:
            log.warning("No market price for run %s: %s", plan.run_id, problem)
        except TimeoutError:
            log.warning(
                "No market price for run %s within %.0f seconds", plan.run_id, self.time_limit
            )
        except Exception as fault:  # Such as an answer in a form we do not know.
            _log_without_message(plan.run_id, fault)
        return Found(MarketStatus.FAILED)

    async def _look_up(self, forecast: Forecast, plan: Plan) -> Found:
        case = plan.case
        if isinstance(case, PriceCase):
            return await self._polymarket.look_up_close(
                AskedClose(
                    ticker=case.ticker,
                    country=case.country,
                    currency=case.currency,
                    day=case.day,
                    level=case.level,
                )
            )
        assert forecast.eps_estimate is not None and forecast.eps_basis  # noqa: S101  (the table demands it)
        return await self._polymarket.look_up(
            Asked(
                ticker=case.ticker,
                country=case.country,
                period=case.period,
                eps_estimate=forecast.eps_estimate,
                eps_basis=forecast.eps_basis,
                currency=forecast.currency,
                report_at=forecast.report_at,
                locked_at=forecast.locked_at,
            )
        )


def _log_without_message(run_id: int, fault: Exception) -> None:
    """Where it happened, but not the message: that can hold what the market wrote."""
    where = "".join(traceback.format_tb(fault.__traceback__))
    log.error("The market price for run %s: %s\n%s", run_id, type(fault).__name__, where)
