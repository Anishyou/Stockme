import asyncio
import gzip
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from itertools import pairwise
from typing import Any

import httpx
import pytest

from stockme.sources import Http, Site, SourceError, client

KEY = "very-secret"
Handler = Callable[[httpx.Request], httpx.Response]


def site(answer: Handler, *, key: str = KEY, pause: float = 0.0) -> Site:
    http = Http(httpx.MockTransport(answer), pauses=(0.0, 0.0))
    return http.only({"a.example": pause, "b.example": pause}, {"X-Key": key})


async def failure(answer: Handler, url: str = "https://a.example/", **options: Any) -> str:
    with pytest.raises(SourceError) as caught:
        await site(answer, **options).text(url)
    message = str(caught.value)
    assert KEY not in message
    assert "/secret" not in message
    return message


async def test_a_request() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"eps": 1.5})

    url = "https://a.example/x?from=1&to=2"
    assert await site(answer).json(url, {"symbol": "A&B", "to": "3"}) == {"eps": 1.5}
    assert str(seen[0].url) == "https://a.example/x?from=1&to=3&symbol=A%26B"
    await site(answer).json(url)
    assert str(seen[1].url) == url
    assert seen[0].headers["x-key"] == KEY
    assert seen[0].headers["accept-encoding"] == "gzip"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/",
        "http://a.example/",
        "https://a.example:8443/",
        "https://a.example@evil.example/",
        "https://a.example.evil.example/",
        "file:///etc/passwd",
        "/relative",
        "https://a.example:port/",
        "https://a.example\ud800/",
    ],
)
async def test_only_named_hosts_are_reached_also_after_a_redirect(url: str) -> None:
    await failure(lambda _: pytest.fail("must not be called"), url)

    seen: list[str] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        return httpx.Response(302, headers={"location": url})

    if url != "/relative":  # That one stays on the same host.
        await failure(redirect)
        assert set(seen) == {"a.example"}


async def test_redirects_between_named_hosts_are_followed() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example":
            return httpx.Response(301, headers={"location": "//b.example/new"})
        return httpx.Response(200, text=request.url.path)

    assert await site(answer).text("https://a.example/old") == "/new"
    around = await failure(lambda _: httpx.Response(302, headers={"location": "/secret"}))
    assert "keeps sending us on" in around


@pytest.mark.parametrize(
    ("status", "tries"), [(400, 1), (401, 1), (403, 1), (404, 1), (429, 3), (500, 3), (503, 3)]
)
async def test_refusals(status: int, tries: int) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, text=f"Bad key {KEY}")

    message = await failure(answer, "https://a.example/secret")
    assert message.startswith("a.example ")
    assert f"(status {status})" in message
    assert len(seen) == tries


async def test_a_passing_problem_is_tried_again() -> None:
    answers = iter([httpx.Response(429), httpx.ReadError(KEY), httpx.Response(200, text="ok")])

    def answer(_: httpx.Request) -> httpx.Response:
        result = next(answers)
        if isinstance(result, Exception):
            raise result
        return result

    assert await site(answer).text("https://a.example/") == "ok"


async def test_retry_after_holds_back_everybody() -> None:
    times: list[float] = []

    def answer(_: httpx.Request) -> httpx.Response:
        times.append(time.monotonic())
        if len(times) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, text="ok")

    http = Http(httpx.MockTransport(answer), pauses=(0.0, 0.0))
    first, second = (http.only({"a.example": 0.0}) for _ in range(2))
    await asyncio.gather(first.text("https://a.example/1"), second.text("https://a.example/2"))
    assert times[1] - times[0] >= 0.95


async def test_there_is_a_pause_between_tries() -> None:
    times: list[float] = []

    def answer(_: httpx.Request) -> httpx.Response:
        times.append(time.monotonic())
        return httpx.Response(500)

    http = Http(httpx.MockTransport(answer), pauses=(0.1, 0.2))
    with pytest.raises(SourceError):
        await http.only({"a.example": 0.0}).text("https://a.example/")
    first, second = (later - earlier for earlier, later in pairwise(times))
    assert first >= 0.095
    assert second >= 0.195


async def test_a_shorter_wait_does_not_replace_a_longer_one() -> None:
    gate = client._Gate()
    gate.block(3600)
    gate.block(1)
    with pytest.raises(SourceError, match="longer pause"):
        await gate.turn()


async def test_who_waits_already_also_keeps_to_a_new_wait() -> None:
    gate = client._Gate()
    gate.block(0.05)
    started = time.monotonic()
    waiting = asyncio.create_task(gate.turn())
    await asyncio.sleep(0.01)
    gate.block(0.3)
    await waiting
    assert time.monotonic() - started >= 0.3


async def test_large_json_is_read_beside_other_work(monkeypatch: pytest.MonkeyPatch) -> None:
    threads: list[bool] = []
    real = json.loads

    def loads(body: bytes) -> Any:
        threads.append(threading.current_thread() is threading.main_thread())
        return real(body)

    monkeypatch.setattr(client.json, "loads", loads)
    for size in (10, client.LARGE):
        body = json.dumps("x" * size).encode()
        answer = site(lambda _, body=body: httpx.Response(200, content=body))
        assert await answer.json("https://a.example/") == "x" * size
    assert threads == [True, False]
    broken = site(lambda _: httpx.Response(200, content=b"[" * (client.LARGE + 1)))
    with pytest.raises(SourceError, match="cannot be read"):
        await broken.json("https://a.example/")


@pytest.mark.parametrize("value", ["3600", "9" * 400, "date"])
async def test_a_long_wait_is_not_sat_out(value: str) -> None:
    calls = 0
    if value == "date":
        value = format_datetime(datetime.now(UTC) + timedelta(hours=1), usegmt=True)

    def answer(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": value})

    limited = site(answer)
    for _ in range(2):
        with pytest.raises(SourceError, match="longer pause"):
            await limited.text("https://a.example/")
    assert calls == 1


async def test_connectors_share_the_limit_of_a_host() -> None:
    times: list[float] = []

    def answer(_: httpx.Request) -> httpx.Response:
        times.append(time.monotonic())
        return httpx.Response(200)

    http = Http(httpx.MockTransport(answer))
    fast, slow = http.only({"a.example": 0.0}), http.only({"a.example": 0.05})
    urls = [(one, f"https://a.example/{n}") for n in range(4) for one in (fast, slow)]
    await asyncio.gather(*(one.text(url) for one, url in urls))
    gaps = [later - earlier for earlier, later in pairwise(times)]
    assert len(gaps) == 7
    # Without a shared limit most gaps are near zero. A busy computer moves single ones a little.
    assert min(gaps) >= 0.03
    assert sum(gaps) >= 0.33


async def endless(piece: bytes) -> AsyncIterator[bytes]:
    while True:
        yield piece


async def test_a_response_without_end_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "SIZE_LIMIT", 1_000_000)
    message = await failure(lambda _: httpx.Response(200, content=endless(b"x" * 10_000)))
    assert "sent more than 1 MB" in message


async def test_the_size_counts_after_unpacking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "SIZE_LIMIT", 1_000_000)

    def packed(size: int, encoding: str = "gzip") -> Handler:
        body = gzip.compress(b"x" * size)
        return lambda _: httpx.Response(200, content=body, headers={"content-encoding": encoding})

    assert len(await site(packed(1_000_000)).text("https://a.example/")) == 1_000_000
    assert "sent more than" in await failure(packed(1_000_001))
    # Packed twice, a few bytes could become gigabytes in one step.
    assert "cannot be read" in await failure(packed(10, "gzip, gzip"))


async def test_a_slow_answer_runs_into_the_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "TIME_LIMIT", 0.05)

    async def drip() -> AsyncIterator[bytes]:
        while True:
            yield b"x"
            await asyncio.sleep(0.01)

    assert "in time" in await failure(lambda _: httpx.Response(200, content=drip()))


@pytest.mark.parametrize("body", [b"<html>very-secret", b"\xff\xfe\xfd", b"[" * 200_000])
async def test_an_answer_that_is_not_json(body: bytes) -> None:
    with pytest.raises(SourceError, match="cannot be read") as caught:
        await site(lambda _: httpx.Response(200, content=body)).json("https://a.example/")
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    ("charset", "body", "text"),
    [
        ("; charset=iso-8859-1", "Größe".encode("latin-1"), "Größe"),
        ("", "Größe".encode(), "Größe"),
        ("; charset=made-up", "Größe".encode(), "Größe"),
        ("; charset=idna", b"\xff", "\ufffd"),
        ("", b"a\xffb", "a\ufffdb"),
    ],
)
async def test_charsets(charset: str, body: bytes, text: str) -> None:
    headers = {"content-type": f"text/html{charset}"}
    answer = httpx.Response(200, content=body, headers=headers)
    assert await site(lambda _: answer).text("https://a.example/") == text


async def test_keys_stay_out_of_logs_and_errors(caplog: pytest.LogCaptureFixture) -> None:
    def quoting(_: httpx.Request) -> httpx.Response:
        raise httpx.LocalProtocolError(f"Illegal header value b'{KEY}'")

    with caplog.at_level(logging.DEBUG):
        good = site(lambda _: httpx.Response(200))
        await good.text("https://a.example/", {"token": KEY})
        try:
            await site(quoting).text(f"https://a.example/?token={KEY}")
        except SourceError as error:
            assert "not usable" in str(error)
            logging.getLogger().error("It failed", exc_info=error)
        assert "not usable" in await failure(quoting, key=f"{KEY}ü")
    assert KEY not in caplog.text
    assert KEY not in repr(good)
