"""EODHD takes its key only in the address. These tests prove that it gets no further."""

import json
import logging
import traceback
from collections.abc import AsyncIterator
from typing import Any

import httpcore
import httpx
import pytest

from stockme.sources import EodhdNews, EodhdPrices, Http, Site, SourceError, client
from stockme.sources.client import NotSentError
from stockme.sources.eodhd import HOST
from tests.eodhd import KEY, Enter, Eodhd, article, close, enter  # noqa: F401
from tests.test_source_client import Handler, endless

TRACES = (KEY, "api_token")


def site(transport: httpx.AsyncBaseTransport) -> Site:
    http = Http(transport, pauses=(0.0, 0.0))
    return http.only({HOST: 0.0, "other.example": 0.0}, key_in_address={"api_token": KEY})


def clean(words: str) -> None:
    for trace in TRACES:
        assert trace not in words


async def test_the_key_goes_to_the_source_and_nowhere_else() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    transport = httpx.MockTransport(answer)
    with_key, http = site(transport), Http(transport)
    # A connector cannot replace it, not even by accident.
    await with_key.json(f"https://{HOST}/api/news?api_token=x", {"s": "SAP.XETRA"})
    assert seen[0].url.params["api_token"] == KEY
    clean(str(seen[0].headers))
    clean(repr(with_key) + str(vars(http)))
    await http.only({HOST: 0.0}).json(f"https://{HOST}/api/news")
    assert "api_token" not in seen[1].url.params


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/",
        f"https://evil.example/?api_token={KEY}",
        "https://other.example/",  # Not even to a host that the connector named.
        f"https://{HOST}/elsewhere",
        "http://eodhd.com/api/news",
        "/elsewhere",
        "",
    ],
)
async def test_no_redirect_is_followed(target: str) -> None:
    seen: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(302, headers={"location": target})

    with pytest.raises(SourceError, match="sent us on") as caught:
        await site(httpx.MockTransport(redirect)).json(f"https://{HOST}/api/news")
    assert len(seen) == 1
    clean(str(caught.value))


@pytest.mark.parametrize("target", ["https://xn--/", "https://xn--a.example/", "https://a:b/"])
async def test_a_redirect_that_cannot_be_read_was_an_answer_all_the_same(target: str) -> None:
    def redirect(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": target})

    with pytest.raises(SourceError) as caught:
        await site(httpx.MockTransport(redirect)).json(f"https://{HOST}/api/news")
    assert not isinstance(caught.value, NotSentError)  # So its calls stay counted.
    assert caught.value.__context__ is None
    clean(str(caught.value))


@pytest.mark.parametrize("url", ["https://evil.example/", "http://eodhd.com/", "https://[x"])
async def test_it_is_not_sent_to_other_hosts(url: str) -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        pytest.fail("must not be called")

    with pytest.raises(SourceError) as caught:
        await site(httpx.MockTransport(refuse)).json(url)
    clean(everything_in(caught.value))


def fault(kind: type[Exception]) -> Handler:
    def answer(request: httpx.Request) -> httpx.Response:
        raise kind(f"It failed: {request.url}")

    return answer


def status(number: int) -> Handler:
    # Like a server that repeats the address on its error page and in its headers.
    return lambda request: httpx.Response(
        number, text=str(request.url), headers={"x-address": str(request.url)}
    )


FAULTS: list[Handler] = [
    *(fault(kind) for kind in (httpx.ConnectError, httpx.ReadTimeout, httpx.LocalProtocolError)),
    *(fault(kind) for kind in (httpx.DecodingError, httpx.InvalidURL, TimeoutError)),
    *(status(number) for number in (400, 401, 402, 403, 404, 429, 500)),
    lambda request: httpx.Response(200, text=f"<html>{request.url}"),
    lambda request: httpx.Response(200, content=endless(str(request.url).encode())),
    lambda request: httpx.Response(200, headers={"content-encoding": str(request.url)}),
]


def everything_in(error: BaseException) -> str:
    """Also what hangs on it, such as an exception of httpx, which carries the request."""
    parts = [str(error), repr(error), str(vars(error)), "".join(traceback.format_exception(error))]
    for other in (error.__cause__, error.__context__):
        assert other is None, repr(other)
    return "\n".join(parts)


@pytest.mark.parametrize("answer", FAULTS)
async def test_no_error_and_no_log_holds_it(
    answer: Handler, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(client, "SIZE_LIMIT", 10_000)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(SourceError) as caught:
            await site(httpx.MockTransport(answer)).json(f"https://{HOST}/api/news")
        logging.getLogger("stockme").error("It failed", exc_info=caught.value)
    clean(everything_in(caught.value))
    clean(caplog.text + str([vars(record) for record in caplog.records]))


async def test_the_real_way_out_logs_nothing_of_it(caplog: pytest.LogCaptureFixture) -> None:
    """Down to the bytes on the wire, because httpcore logs the headers of every answer."""
    body = b"[]"

    class Wire(httpcore.AsyncMockStream):
        sent = b""

        async def write(self, buffer: bytes, *_: Any, **__: Any) -> None:
            Wire.sent += buffer

    class Network(httpcore.AsyncMockBackend):
        async def connect_tcp(self, *_: Any, **__: Any) -> httpcore.AsyncNetworkStream:
            return Wire(
                [
                    b"HTTP/1.1 200 OK\r\n",
                    f"X-Address: https://{HOST}/?api_token={KEY}\r\n".encode(),
                    f"Content-Length: {len(body)}\r\n\r\n".encode(),
                    body,
                ]
            )

    class Real(httpx.AsyncBaseTransport):
        def __init__(self) -> None:
            self.pool = httpcore.AsyncConnectionPool(network_backend=Network([]))

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            url = httpcore.URL(
                scheme=request.url.raw_scheme,
                host=request.url.raw_host,
                port=request.url.port,
                target=request.url.raw_path,
            )
            answer = await self.pool.handle_async_request(
                httpcore.Request(request.method, url, headers=request.headers.raw)
            )

            class Body(httpx.AsyncByteStream):
                async def __aiter__(self) -> AsyncIterator[bytes]:
                    async for piece in answer.stream:  # type: ignore[union-attr]
                        yield piece

            return httpx.Response(answer.status, headers=answer.headers, stream=Body())

    with caplog.at_level(logging.DEBUG):
        assert await site(Real()).json(f"https://{HOST}/api/news") == []
    assert f"api_token={KEY}".encode() in Wire.sent  # It did leave this way.
    clean(caplog.text)


@pytest.mark.parametrize("number", [200, 302, 401, 402, 403, 404, 429, 500])
async def test_nothing_that_is_stored_or_shown_holds_it(
    enter: Enter,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
    number: int,
) -> None:
    address = f"https://{HOST}/api/news?s=SAP.XETRA&api_token={KEY}"
    eodhd = Eodhd(
        news=[article(1), article(2, link=address), article(3, content=address)],
        prices=[close(2, note=address), close(3, date=address)],
        status={"": number},
    )
    with caplog.at_level(logging.DEBUG):
        async with enter(eodhd=eodhd) as world:
            await world.add("SAP", report_in=30)
            shown = [await world.collect(), await world.sources()]
            await world.catch_up()
            tables = await world.rows(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )
            assert len(tables) > 15
            for (table,) in tables:
                shown += [row[0] for row in await world.rows(f"SELECT t::text FROM {table} t")]
            if number == 200:
                assert (await world.rows("SELECT count(*) FROM source_documents"))[0][0] == 1
                assert (await world.rows("SELECT count(*) FROM daily_prices"))[0][0] == 2
    assert eodhd.requests
    assert all(request.url.params["api_token"] == KEY for request in eodhd.requests)
    clean(json.dumps(shown))
    clean(caplog.text)


async def test_the_settings_do_not_show_it(enter: Enter) -> None:  # noqa: F811
    async with enter() as world:
        clean(repr(world.app.state.settings) + str(world.app.state.settings.model_dump()))
        for source in world.app.state.collector.sources:
            assert isinstance(source, EodhdNews | EodhdPrices)
            clean(repr(source))
