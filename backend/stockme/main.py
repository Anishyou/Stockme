import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stockme import closing_prices
from stockme.api import (
    budget,
    by_itself,
    chat,
    companies,
    events,
    health,
    ideas,
    lab,
    lineups,
    looking_back,
    price_questions,
    runs,
    sources,
    who_says_what,
)
from stockme.api.starting import Starter
from stockme.by_itself.loop import ForecastsByItself
from stockme.config import Settings, get_settings
from stockme.forecasting.calls import Tools
from stockme.forecasting.obstacles import CannotStart
from stockme.forecasting.runner import Runner
from stockme.looking_back.by_itself import ByItself
from stockme.looking_back.desk import LookBackDesk
from stockme.markets import Polymarket, PriceSaver
from stockme.providers import Providers, usable_providers
from stockme.questions.closes import Closes
from stockme.questions.recorder import Recorder
from stockme.questions.terms import CannotAsk
from stockme.sources import SOURCES, Collector, EodhdNews, Http, Source, usable_sources


async def refuse_unstorable_value(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "A value is outside the range that can be stored"}, 422)


async def explain_bad_input(_: Request, error: Exception) -> Response:
    """Like FastAPI's own answer, but it does not repeat the input.

    Repeating it fails when the input is not valid text, which turns a refusal into a crash.
    """
    assert isinstance(error, RequestValidationError)  # noqa: S101  (registered for this type)
    problems = [{key: e[key] for key in ("type", "loc", "msg")} for e in error.errors()]
    return Response(json.dumps({"detail": problems}), 422, media_type="application/json")


def create_app(
    settings: Settings | None = None,
    providers: Providers | None = None,
    http: Http | None = None,
    source_kinds: Sequence[type[Source]] = SOURCES,
    closes: Closes | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    # Whoever waits for a lock must then see what the one before has written. A database
    # can have a stricter level as its default, which would show the state before the wait.
    engine = create_async_engine(
        settings.sqlalchemy_url(), pool_pre_ping=True, isolation_level="READ COMMITTED"
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    providers = usable_providers(settings) if providers is None else providers
    http = http or Http()
    polymarket = Polymarket(http)
    prices = PriceSaver(sessions, polymarket, providers)
    tools = Tools(
        sessions=sessions,
        providers=providers,
        slots=asyncio.Semaphore(settings.max_parallel_calls),
    )
    runner = Runner(tools, after_lock=prices.save if settings.save_market_prices else None)
    look_backs = LookBackDesk(tools, settings.run_budget_usd)
    recorder = Recorder(sessions, closes) if closes else None
    collector = Collector(usable_sources(source_kinds, settings, http), sessions)
    news = [source for source in collector.sources if source.news and source.daily]
    looks_back = ByItself(sessions, look_backs, news if settings.collect_daily else ())
    desk = chat.open_desk(settings, sessions, providers, closes)
    forecasts = ForecastsByItself(
        sessions,
        Starter(runner, desk.ask_prices, settings.run_budget_usd),
        closes,
        news if settings.collect_daily else (),
    )
    for source in news:
        if isinstance(source, EodhdNews):
            source.awaited = looks_back.awaited_news

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            await runner.recover()
            await look_backs.recover()
            if settings.collect_daily:
                collector.start_daily()
            if recorder:  # It needs no network, so there is no switch.
                recorder.start()
            looks_back.start()  # Both do nothing until the owner has switched them on.
            forecasts.start()
            yield
            # First, so that they start nothing any more.
            await asyncio.gather(looks_back.close(), forecasts.close())
            await asyncio.gather(collector.close(), look_backs.stop_all(), runner.stop_all())
            await runner.close_providers()  # Only now, because both ask the same models.
            if recorder:
                await recorder.close()
        finally:
            await http.close()
            await engine.dispose()

    app = FastAPI(title="Stockme", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.runner = runner
    app.state.look_backs = look_backs
    app.state.look_backs_by_itself = looks_back
    app.state.forecasts_by_itself = forecasts
    app.state.desk = desk
    app.state.prices = prices
    app.state.collector = collector
    app.state.closes = closes
    app.state.recorder = recorder
    app.state.polymarket = polymarket
    app.state.source_kinds = source_kinds
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["content-type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    app.add_exception_handler(RequestValidationError, explain_bad_input)
    app.add_exception_handler(DataError, refuse_unstorable_value)
    app.add_exception_handler(CannotAsk, price_questions.refuse_to_ask)
    app.add_exception_handler(CannotStart, runs.refuse_to_start)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(companies.router)
    api.include_router(lineups.router)
    api.include_router(runs.router)
    api.include_router(chat.router)
    api.include_router(sources.router)
    api.include_router(budget.router)
    api.include_router(events.router)
    api.include_router(price_questions.router)
    api.include_router(who_says_what.router)
    api.include_router(lab.router)
    api.include_router(looking_back.router)
    api.include_router(ideas.router)
    api.include_router(by_itself.router)
    app.include_router(api)
    return app


app = create_app(closes=closing_prices)
