"""The one way in which connectors reach the internet."""

import asyncio
import html
import json
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

import httpx

from stockme.retries import retry_after

TIME_LIMIT = 30.0  # For one request, from the connection to the last byte.
SIZE_LIMIT = 25_000_000  # Unpacked. Annual reports are HTML of many megabytes.
LONGEST_WAIT = 60.0
LONGEST_BLOCK = 86_400.0
MAX_REDIRECTS = 5
# Those that a source gives to everybody to try it out. They are no secret, and "demo" is
# also in every "democracy".
PUBLIC_KEYS = {"demo"}
LARGE = 1_000_000  # Reading JSON above this size would hold up everything else.

REFUSALS = {
    400: "did not accept the request",
    401: "refused the key",
    402: "has no calls left for this key",
    403: "refused this request",
    404: "has nothing at this address",
    429: "is limiting the number of requests",
}

# httpx logs the full address of every request at INFO, and httpcore the headers of every
# answer at DEBUG, which can repeat it. Keys belong in headers, but one source takes its
# key only in the address, and that must not end up in a log.
for name in ("httpx", "httpcore"):
    logging.getLogger(name).setLevel(logging.WARNING)


class SourceError(Exception):
    """A source that did not deliver.

    The message is shown, so it never repeats a key, an address or what the source wrote.
    No other exception hangs on it either, because those of httpx carry the whole request.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        # What the source answered with. 200 if the trouble is with the content, and
        # None if no answer came.
        self.status = status


class NotSentError(SourceError):
    """The last try never reached the source, so it cannot have counted there.

    The next request would not get out either, whatever it asks for.
    """


class _PassingError(SourceError):
    """Worth another try."""


class _NoConnectionError(_PassingError, NotSentError):
    pass


@dataclass(frozen=True)
class _Answer:
    body: bytes
    charset: str | None
    moved_to: str | None = None


class _Gate:
    """Lets one request after the other through to a host, with a pause in between."""

    def __init__(self) -> None:
        self.pause = 0.0
        self._free_at = 0.0
        self._lock = asyncio.Lock()

    async def turn(self) -> None:
        async with self._lock:
            # Checked again after each wait, because the host may have asked for
            # a longer one meanwhile.
            while (wait := self._free_at - time.monotonic()) > 0:
                if wait > LONGEST_WAIT:
                    raise NotSentError("The source asked for a longer pause. Try again later")
                await asyncio.sleep(wait)
            self._free_at = time.monotonic() + self.pause

    def block(self, seconds: float) -> None:
        until = time.monotonic() + min(seconds, LONGEST_BLOCK)
        self._free_at = max(self._free_at, until)


class Http:
    """One for the whole service, so that connectors with the same host share its limit."""

    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        pauses: tuple[float, ...] = (2.0, 10.0),
    ) -> None:
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=None,  # noqa: S113  (a time limit on the whole request is set below)
            # Other encodings can unpack a small piece into something gigantic.
            headers={"User-Agent": "research-client", "Accept-Encoding": "gzip"},
        )
        self._gates: dict[str, _Gate] = {}
        self._pauses = pauses

    def only(
        self,
        hosts: Mapping[str, float],
        headers: Mapping[str, str] | None = None,
        *,
        key_in_address: Mapping[str, str] | None = None,
        once: bool = False,
    ) -> "Site":
        """Access to these hosts and no others.

        Each host comes with the seconds between two requests to it. If connectors
        disagree, the longest pause counts. The headers, which may hold a key, are
        sent to all of these hosts.

        `key_in_address` is only for a source that takes its key nowhere else. It is added
        here, so that a connector never holds such an address, and redirects are refused.
        `once` is for a source that counts requests: a failed one is not tried again.
        """
        for host, pause in hosts.items():
            gate = self._gates.setdefault(host, _Gate())
            gate.pause = max(gate.pause, pause)
        return Site(self, frozenset(hosts), dict(headers or {}), dict(key_in_address or {}), once)

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch(self, address: httpx.URL, headers: Mapping[str, str], once: bool) -> _Answer:
        """One answer, after a few tries if it has to be. Redirects are left to the caller."""
        gate = self._gates[address.host]
        for pause in () if once else self._pauses:
            await gate.turn()
            try:
                return await self._try(address, headers, gate)
            except _PassingError:
                await asyncio.sleep(pause)
        await gate.turn()
        return await self._try(address, headers, gate)

    async def _try(self, address: httpx.URL, headers: Mapping[str, str], gate: _Gate) -> _Answer:
        host = address.host
        problem: SourceError
        try:
            async with (
                asyncio.timeout(TIME_LIMIT),
                self._client.stream("GET", address, headers=headers) as response,
            ):
                return await _read(response, host, gate)
        except TimeoutError:
            problem = _PassingError(f"{host} did not answer in time")
        except (httpx.LocalProtocolError, UnicodeEncodeError):
            # The first of these repeats the whole header in its message.
            problem = NotSentError(f"The key or name to use at {host} is not usable")
        except httpx.DecodingError:
            problem = SourceError(f"{host} sent an answer that cannot be read", 200)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError):
            problem = _NoConnectionError(f"The connection to {host} failed")
        except (httpx.InvalidURL, UnicodeError):
            # Of a redirect, which httpx reads even if nobody follows it. So this was an answer.
            problem = SourceError(f"{host} sent us on to an address that cannot be used")
        except httpx.HTTPError:
            problem = _PassingError(f"The connection to {host} failed")
        # Out here, so that the exception of httpx does not hang on it.
        raise problem


class Site:
    """What a connector gets: the hosts that it named, and nothing else."""

    def __init__(
        self,
        http: Http,
        hosts: frozenset[str],
        headers: dict[str, str],
        key_in_address: dict[str, str],
        once: bool,
    ) -> None:
        self._http = http
        self._hosts = hosts
        self._headers = headers
        self._key_in_address = key_in_address
        self._once = once

    def repeats_key(self, *texts: str) -> bool:
        """Whether a source wrote the key into what it sent, so that it must not be stored."""
        keys = {key for key in self._key_in_address.values() if key not in PUBLIC_KEYS}
        # Any sign can be written as &#46; in HTML and as %2E in an address, and that again
        # as %252E.
        plain = {form for text in texts for form in (text, html.unescape(text))}
        written = {form for text in plain for form in (text, unquote(text), unquote(unquote(text)))}
        return any(key in text for key in keys for text in written)

    async def text(self, url: str, params: Mapping[str, str] | None = None) -> str:
        answer = await self._get(url, params)
        try:
            return answer.body.decode(answer.charset or "utf-8", errors="replace")
        except (LookupError, UnicodeError):  # A charset that does not exist.
            return answer.body.decode(errors="replace")

    async def json(self, url: str, params: Mapping[str, str] | None = None) -> Any:
        answer = await self._get(url, params)
        try:
            if len(answer.body) > LARGE:
                return await asyncio.to_thread(json.loads, answer.body)
            return json.loads(answer.body)
        except (ValueError, RecursionError):
            pass
        raise SourceError("The source sent an answer that cannot be read", 200)

    async def _get(self, url: str, params: Mapping[str, str] | None) -> _Answer:
        kind: type[SourceError] = NotSentError
        try:
            address = httpx.URL(url).copy_merge_params({**(params or {}), **self._key_in_address})
            for _ in range(MAX_REDIRECTS + 1):
                if address.scheme != "https" or address.port or address.host not in self._hosts:
                    problem = "The source pointed to an address outside its own hosts"
                    break
                answer = await self._http.fetch(address, self._headers, self._once)
                kind = SourceError
                if answer.moved_to is None:
                    return answer
                if self._key_in_address:
                    problem = "The source sent us on, which is refused with a key in the address"
                    break
                address = address.join(answer.moved_to)
            else:
                problem = "The source keeps sending us on to other addresses"
        except (httpx.InvalidURL, UnicodeError):
            problem = "The source gave an address that cannot be used"
        raise kind(problem)


async def _read(response: httpx.Response, host: str, gate: _Gate) -> _Answer:
    status = response.status_code
    if response.is_redirect:
        return _Answer(b"", None, moved_to=response.headers.get("location", ""))
    if status != 200:
        problem = f"{host} {REFUSALS.get(status, 'failed')} (status {status})"
        if status not in (408, 429) and status < 500:
            raise SourceError(problem, status)
        if wait := retry_after(response.headers.get("retry-after")):
            gate.block(wait)
        raise _PassingError(problem, status)
    if response.headers.get("content-encoding", "identity").strip().lower() not in (
        "identity",
        "gzip",
    ):
        raise SourceError(f"{host} sent an answer that cannot be read", 200)
    body = bytearray()
    async for piece in response.aiter_bytes():
        body += piece
        if len(body) > SIZE_LIMIT:
            raise SourceError(f"{host} sent more than {SIZE_LIMIT // 1_000_000} MB", 200)
    return _Answer(bytes(body), response.charset_encoding)
