"""The EDGAR connector, against made-up answers.

None of these pages is a real response: the SEC refused the requests of the machine on
which this was built. They follow the layout that EDGAR is known to have, and are to be
replaced by saved real ones, see docs/specs/011-edgar.md.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from stockme.config import Settings
from stockme.main import create_app
from stockme.sources import SOURCES, Http
from stockme.sources import edgar as edgar_module
from stockme.sources.documents import SHARES, choose_documents
from stockme.sources.edgar import (
    Edgar,
    Section,
    cut,
    exhibits_99,
    public_at,
    report_sections,
    without_cover,
)
from stockme.sources.html import html_to_text
from stockme.sources.models import Kind
from tests.helpers import ScriptedFake

AGENT = "Made-up Example made-up@company.example"
NOW = datetime.now(UTC)
TICKERS = {
    "0": {"cik_str": 1234, "ticker": "EXA", "title": "EXAMPLE CORP"},
    "1": {"cik_str": 77, "ticker": "EXB-B", "title": "EXAMPLE HOLDINGS"},
}


def number_of(order: int) -> str:
    return f"0001234567-26-{order:06}"


@dataclass
class Edgars:
    """A small EDGAR. Each filing is its form, items, age in days and pages by type."""

    filings: list[dict[str, Any]] = field(default_factory=list)
    pages: dict[str, str] = field(default_factory=dict)
    asked: list[httpx.Request] = field(default_factory=list)
    broken: str | None = None  # Addresses that hold this fail.

    def add(self, form: str, days_ago: float, pages: dict[str, str], items: str = "") -> str:
        number = number_of(len(self.filings) + 1)
        folder = f"/Archives/edgar/data/1234/{number.replace('-', '')}"
        at = (NOW - timedelta(days=days_ago)).replace(microsecond=0)
        local = at.astimezone(edgar_module.ZoneInfo("America/New_York"))
        # A day early, so that no test depends on the hour at which it runs.
        filed = f"{local - timedelta(days=1):%Y-%m-%d}"
        rows = ""
        for place, (kind, html) in enumerate(pages.items(), start=1):
            file = f"d{place}.htm"
            self.pages[f"{folder}/{file}"] = html
            rows += (
                f"<tr><td>{place}</td><td>{kind}</td><td><a href='/ix?doc={folder}/{file}'>{file}"
                f"</a> &nbsp;<span>iXBRL</span></td><td>{kind}</td><td>12345</td></tr>"
            )
        self.pages[f"{folder}/{number}-index.htm"] = (
            f"<div><div>Filing Date</div><div>{filed}</div>"
            f"<div>Accepted</div><div>{local:%Y-%m-%d %H:%M:%S}</div></div>"
            "<table><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th>"
            f"<th>Size</th></tr>{rows}</table>"
        )
        self.filings.insert(
            0,
            {
                "accessionNumber": number,
                "form": form,
                "acceptanceDateTime": f"{at:%Y-%m-%dT%H:%M:%S}.000Z",
                "primaryDocument": "d1.htm",
                "reportDate": "2026-09-30",
                "filingDate": filed,
                "items": items,
            },
        )
        return number

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        path = request.url.path
        if self.broken and self.broken in path:
            return httpx.Response(404)
        if path == "/files/company_tickers.json":
            return httpx.Response(200, json=TICKERS)
        if path == "/submissions/CIK0000001234.json":
            columns = {  # One list for each column, as in the real answer.
                key: [filing[key] for filing in self.filings] for key in self.filings[0]
            }
            return httpx.Response(200, json={"filings": {"recent": columns, "files": []}})
        page = self.pages.get(path)
        return httpx.Response(404) if page is None else httpx.Response(200, text=page)


@dataclass
class World:
    app: FastAPI
    client: AsyncClient
    edgar: Edgars

    async def collect(self) -> dict[str, Any]:
        (outcome,) = (await self.client.post("/api/companies/1/collect")).json()
        assert outcome["source"] == "edgar"
        found: dict[str, Any] = outcome
        return found

    async def chosen(self) -> tuple[list[str], list[str]]:
        async with self.app.state.sessions() as session:
            choice = await choose_documents(session, 1, datetime.now(UTC))
        return [d.title for d in choice.taken], [d.title for d in choice.left_out]

    async def rows(self) -> list[Any]:
        statement = "SELECT source_id, title, url, text, published_at FROM source_documents"
        async with self.app.state.sessions() as session:
            return list(await session.execute(text(f"{statement} ORDER BY id")))


Enter = Callable[..., Any]


@pytest.fixture
def enter(settings: Settings, fake: ScriptedFake, monkeypatch: pytest.MonkeyPatch) -> Enter:
    monkeypatch.setattr(edgar_module, "PAUSE", 0.0)

    @asynccontextmanager
    async def world(ticker: str = "EXA") -> AsyncIterator[World]:
        edgar = Edgars()
        http = Http(httpx.MockTransport(edgar.answer), pauses=(0.0, 0.0))
        changed = settings.model_copy(update={"sec_user_agent": AGENT})
        app = create_app(changed, {"fake": fake}, http, [Edgar])
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
        ):
            company = {"name": "Example", "ticker": ticker, "country": "US"}
            assert (await client.post("/api/companies", json=company)).status_code == 201
            yield World(app, client, edgar)

    return world


def words(name: str, size: int) -> str:
    """Paragraphs of about this many bytes."""
    line = f"<p>{name} {'word ' * 20}</p>"
    return line * (size // len(html_to_text(line)))


def quarterly(discussion: int = 5_000, statements: int = 5_000, risks: int = 2_000) -> str:
    return f"""<html><body><ix:header><p>HIDDEN XBRL</p></ix:header>
    <p>FORM 10-Q</p><p>Example Corp</p>
    <table><tr><td>PART I</td></tr>
    <tr><td>Item 1.</td><td>Financial Statements</td><td>3</td></tr>
    <tr><td>Item 2.</td><td>Management&#8217;s Discussion and Analysis</td><td>20</td></tr>
    <tr><td>Item 3.</td><td>Quantitative and Qualitative Disclosures</td><td>30</td></tr>
    <tr><td>PART II</td></tr><tr><td>Item 1.</td><td>Legal Proceedings</td><td>31</td></tr>
    <tr><td>Item 1A.</td><td>Risk Factors</td><td>31</td></tr></table>
    <p>PART I. FINANCIAL INFORMATION</p>
    <p>Item 1. Financial Statements</p>
    <table><tr><td></td><td colspan=2>2026</td><td colspan=2>2025</td></tr>
    <tr><td>Net loss</td><td>$</td><td>(56)</td><td>$</td><td>12</td></tr></table>
    {words("Note", statements)}
    <p>Item 2. Management&#8217;s Discussion and Analysis of Financial Condition</p>
    {words("Discussion", discussion)}
    <p>Item 1A of our annual report says more.</p>
    <p>PART I</p><p>Item 2</p>
    {words("Outlook", 1_000)}
    <p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p>
    <p>Nothing new.</p>
    <p>PART II. OTHER INFORMATION</p><p>Item 1. Legal Proceedings</p>{words("Court", 3_000)}
    <p>Item 1A. Risk Factors</p>{words("Risk", risks)}
    <p>Item 6. Exhibits</p>{words("Contract", 3_000)}<p>SIGNATURES</p></body></html>"""


def release(size: int = 5_000) -> dict[str, str]:
    return {
        "8-K": "<p>FORM 8-K</p><p>Cover</p><p>Item 2.02 Results of Operations</p>"
        "<p>See the exhibit.</p><p>SIGNATURES</p><p>Somebody</p>",
        "EX-10.1": "<p>A contract</p>",
        "EX-99.1": f"<p>Revenue rose.</p>{words('Release', size)}",
        "EX-99.2": "<p>Slides</p>",
    }


async def test_a_quarter_from_edgar_to_a_run(enter: Enter) -> None:
    async with enter() as world:
        report = world.edgar.add("8-K", 60, release(), items="2.02,9.01")
        quarter = world.edgar.add("10-Q", 50, {"10-Q": quarterly()})
        world.edgar.add("4", 40, {"4": "<p>Shares sold</p>"})
        assert await world.collect() == {"source": "edgar", "new": 6, "error": None}

        taken, left_out = await world.chosen()
        assert taken == [
            "10-Q for 2026-09-30: Management's discussion",
            "10-Q for 2026-09-30: Financial statements and notes",
            "10-Q for 2026-09-30: Risk factors",
            "8-K for 2026-09-30: Earnings release (EX-99.1)",
            "8-K for 2026-09-30: Exhibit (EX-99.2)",
            "8-K for 2026-09-30: What happened",
        ]
        assert left_out == []
        rows = {row.title.split(": ")[1]: row for row in await world.rows()}
        discussion = rows["Management's discussion"]
        assert discussion.source_id == f"{quarter}/1of3"
        assert discussion.url == (
            f"https://www.sec.gov/Archives/edgar/data/1234/{quarter.replace('-', '')}/d1.htm"
        )
        # Neither a sentence about an item nor a heading on each page ends a section.
        assert "Item 1A of our annual report" in discussion.text
        assert "Outlook" in discussion.text
        assert "Net loss | $ | (56) | $ | 12" in rows["Financial statements and notes"].text
        assert rows["What happened"].text == ("Item 2.02 Results of Operations\nSee the exhibit.")
        earnings = rows["Earnings release (EX-99.1)"]
        assert earnings.source_id.startswith(report)
        assert earnings.published_at == (NOW - timedelta(days=60)).replace(microsecond=0)
        everything = "".join(row.text for row in rows.values())
        for useless in ("HIDDEN", "Contract", "A contract", "Court", "Cover", "Shares sold"):
            assert useless not in everything
        assert {r.headers["user-agent"] for r in world.edgar.asked} == {AGENT}


async def test_the_release_still_fits_beside_a_long_report(enter: Enter) -> None:
    async with enter() as world:
        world.edgar.add("8-K", 60, release(70_000), items="2.02,9.01")
        world.edgar.add("10-Q", 50, {"10-Q": quarterly(300_000, 600_000, 200_000)})
        other = {"8-K": f"<p>Item 8.01 Other</p>{words('Event', 100_000)}"}
        world.edgar.add("8-K", 20, other, items="8.01")
        assert (await world.collect())["error"] is None
        taken, left_out = await world.chosen()
        assert left_out == []
        assert "8-K for 2026-09-30: Earnings release (EX-99.1), part 1" in taken
        assert "10-Q for 2026-09-30: Financial statements and notes, part 1" in taken
        rows = await world.rows()
        sizes = [len(f"{row.title}{row.url}{row.text}".encode()) for row in rows]
        assert sum(sizes) <= SHARES[Kind.FILING]
        assert any(row.text.endswith(edgar_module.CUT) for row in rows)


async def test_nothing_is_fetched_or_stored_twice(enter: Enter) -> None:
    async with enter() as world:
        world.edgar.add("10-Q", 50, {"10-Q": quarterly()})
        assert (await world.collect())["new"] == 3
        world.edgar.asked.clear()
        assert (await world.collect())["new"] == 0
        assert [r.url.host for r in world.edgar.asked] == ["www.sec.gov", "data.sec.gov"]


async def test_a_half_stored_filing_is_completed(enter: Enter) -> None:
    async with enter() as world:
        world.edgar.add("8-K", 60, release(), items="2.02,9.01")
        world.edgar.broken = "d4.htm"
        assert "has nothing at this address" in (await world.collect())["error"]
        assert await world.rows() == []  # Its parts are counted before the first is stored.
        world.edgar.broken = None
        assert (await world.collect())["new"] == 3

        async with world.app.state.sessions.begin() as session:
            await session.execute(text("ALTER TABLE source_documents DISABLE TRIGGER ALL"))
            await session.execute(text("DELETE FROM source_documents WHERE source_id LIKE '%2of3'"))
            await session.execute(text("ALTER TABLE source_documents ENABLE TRIGGER ALL"))
        assert (await world.collect())["new"] == 1
        assert len(await world.rows()) == 3


async def test_old_filings_are_not_fetched(enter: Enter) -> None:
    async with enter() as world:
        world.edgar.add("10-K", 130, {"10-K": "<p>Old</p>"})
        assert (await world.collect())["new"] == 0
        assert len(world.edgar.asked) == 2


async def test_a_ticker_that_the_sec_does_not_list(enter: Enter) -> None:
    async with enter("NOPE") as world:
        assert (await world.collect())["error"] == ("The SEC lists no company with the ticker NOPE")


async def test_share_classes_are_found_in_any_style(enter: Enter) -> None:
    async with enter("EXB.B") as world:
        await world.collect()
        assert world.edgar.asked[-1].url.path == "/submissions/CIK0000000077.json"


async def test_an_unknown_answer_is_an_error_of_the_source(enter: Enter) -> None:
    async with enter() as world:
        world.edgar.add("8-K", 60, release(), items="2.02")
        world.edgar.filings[0]["acceptanceDateTime"] = "yesterday"
        assert "in a form that is not known" in (await world.collect())["error"]
    with pytest.raises(edgar_module.SourceError, match="not known"):
        public_at("An index without a time", date(2026, 10, 30))


def test_it_is_off_without_a_name_and_registered(settings: Settings) -> None:
    assert Edgar in SOURCES
    for blank in (None, "", "  "):
        changed = settings.model_copy(update={"sec_user_agent": blank})
        assert Edgar.from_settings(changed, Http()) is None


@pytest.mark.parametrize(
    ("accepted", "filed", "utc"),
    [
        ("2026-10-29 16:05:12", "2026-10-29", "2026-10-29T20:05:12"),  # Summer time
        ("2026-11-05 16:05:12", "2026-11-05", "2026-11-05T21:05:12"),
        ("2026-11-01 01:30:00", "2026-10-30", "2026-11-01T06:30:00"),  # Twice: the later one.
        # Sent too late for the day, so nobody could read it before 6:00 on the next one.
        ("2026-11-05 18:04:00", "2026-11-06", "2026-11-06T11:00:00"),
        ("2026-10-30 21:00:00", "2026-11-02", "2026-11-02T11:00:00"),  # Over a weekend
        ("2026-11-05 17:31:00", "2026-11-05", "2026-11-05T22:31:00"),  # Sent just in time
    ],
)
def test_a_filing_counts_from_when_the_public_could_read_it(
    accepted: str, filed: str, utc: str
) -> None:
    at = public_at(f"Filing Date\n{filed}\nAccepted\n{accepted}", date.fromisoformat(filed))
    assert at == datetime.fromisoformat(utc).replace(tzinfo=UTC)


def test_exhibits_are_found_with_and_without_a_description() -> None:
    index = html_to_text(
        "<table><tr><td>1<td>8-K<td>main.htm iXBRL<td>8-K<td>5"
        "<tr><td>2<td><td>ex991.htm<td>EX-99.1<td>5<tr><td>3<td>Slides<td>s.pdf<td>EX-99.2<td>5"
        "<tr><td>4<td>EX-99<td>more.html<td>EX-99<td>5<tr><td>5<td>x<td>c.htm<td>EX-10.1<td>5"
        "</table>"
    )
    assert exhibits_99(index) == [("99.1", "ex991.htm"), ("99", "more.html")]


def test_an_annual_report_and_one_without_the_usual_headings() -> None:
    body = "Some text.\n" * 200
    annual = (
        f"Item 7.\nManagement's Discussion and Analysis\n{body}Item 8 - Financial Statements\n"
        f"{body}Item 9. Changes in Accountants\n{body}Item 1A. Risk Factors\n{body}"
    )
    names = [section.name for section in report_sections("10-K/A", "", annual)]
    assert names == ["Management's discussion", "Financial statements and notes", "Risk factors"]

    (whole,) = report_sections("10-Q", "", f"Executive overview\n{body}")
    assert (whole.name, whole.text) == ("Text", f"Executive overview\n{body}")


def test_an_event_without_the_usual_lines_stays_whole() -> None:
    assert without_cover("Something\nelse") == "Something\nelse"


def test_long_texts_are_cut_between_lines_and_not_inside_a_table() -> None:
    table = "\n".join(f"Row {n} | 1 | 2" for n in range(1000))
    before = "é " * 10_000
    parts = list(cut([Section("Notes", "u", f"{before}\nBalance\n{table}", 80_000)], 100_000))
    assert [title for title, _, _ in parts] == ["Notes, part 1", "Notes, part 2"]
    assert parts[1][2].startswith("Balance\nRow 0 | 1 | 2")

    # One endless line is cut anywhere, but never inside a character.
    parts = list(cut([Section("Notes", "u", "é" * 30_000, 50_000)], 100_000))
    assert "".join(text for _, _, text in parts) == "é" * 25_000 + f"\n{edgar_module.CUT}"
    assert list(cut([Section("Empty", "u", " ", 50)], 100_000)) == []
