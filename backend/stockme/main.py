import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stockme.api import companies, health
from stockme.config import Settings, get_settings


async def refuse_unstorable_value(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "A value is outside the range that can be stored"}, 422)


async def explain_bad_input(_: Request, error: Exception) -> Response:
    """Like FastAPI's own answer, but it does not repeat the input.

    Repeating it fails when the input is not valid text, which turns a refusal into a crash.
    """
    assert isinstance(error, RequestValidationError)  # noqa: S101  (registered for this type)
    problems = [{key: e[key] for key in ("type", "loc", "msg")} for e in error.errors()]
    return Response(json.dumps({"detail": problems}), 422, media_type="application/json")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = create_async_engine(settings.sqlalchemy_url(), pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(title="Stockme", version="0.1.0", lifespan=lifespan)
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["content-type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    app.add_exception_handler(RequestValidationError, explain_bad_input)
    app.add_exception_handler(DataError, refuse_unstorable_value)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(companies.router)
    app.include_router(api)
    return app


app = create_app()
