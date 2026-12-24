from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from tests.helpers import EPS_RESULT, YESTERDAY, add_event, add_result, report_is_out, start_run

SAMPLE = {"name": "Example AG", "ticker": "exa", "country": "DE", "isin": "DE0001234567"}


def event(**changes: Any) -> dict[str, Any]:
    return {
        "period": "2027-Q1",
        "report_at": "2027-04-22T07:00:00+02:00",
        "eps_estimate": "1.4500",
        "eps_basis": "ifrs",
        "currency": "EUR",
        **changes,
    }


async def add_company(client: AsyncClient, **changes: Any) -> int:
    response = await client.post("/api/companies", json={**SAMPLE, **changes})
    assert response.status_code == 201, response.text
    company_id: int = response.json()["id"]
    return company_id


async def test_company_gets_its_home_index(client: AsyncClient) -> None:
    await add_company(client)
    await add_company(client, name="Sample Inc", ticker="SMP", country="US", isin=None)
    companies = (await client.get("/api/companies")).json()
    assert [(c["ticker"], c["home_index"]) for c in companies] == [
        ("EXA", "DAX"),
        ("SMP", "S&P 500"),
    ]
    only_us = (await client.get("/api/companies", params={"country": "US"})).json()
    assert [c["ticker"] for c in only_us] == ["SMP"]


async def test_same_ticker_is_refused_only_within_a_country(client: AsyncClient) -> None:
    await add_company(client)
    duplicate = await client.post("/api/companies", json={**SAMPLE, "isin": None})
    assert duplicate.status_code == 409
    await add_company(client, country="US", isin=None)


@pytest.mark.parametrize(
    "bad",
    [
        {"country": "FR"},
        {"ticker": "A B"},
        {"name": "  "},
        {"name": "a\x00b"},
        {"isin": "123"},
        {"isin": "DE000123456\u0667"},
        {"surprise": 1},
    ],
)
async def test_bad_company_is_refused(client: AsyncClient, bad: dict[str, Any]) -> None:
    assert (await client.post("/api/companies", json={**SAMPLE, **bad})).status_code == 422


async def test_event_keeps_the_moment_across_time_zones(client: AsyncClient) -> None:
    company_id = await add_company(client)
    created = await client.post(f"/api/companies/{company_id}/events", json=event())
    assert created.status_code == 201
    stored = (await client.get("/api/events")).json()[0]
    assert datetime.fromisoformat(stored["report_at"]) == datetime(2027, 4, 22, 5, tzinfo=UTC)
    assert stored["eps_estimate"] == "1.4500"
    assert stored["company"]["ticker"] == "EXA"


@pytest.mark.parametrize(
    "bad",
    [
        {"report_at": "2027-04-22T07:00:00"},
        {"report_at": "9999-12-31T23:59:59-05:00"},
        {"report_at": "0001-01-01T00:00:00+02:00"},
        {"report_at": 20270422},
        {"report_at": "20270422"},
        {"period": "Q1 2027"},
        {"period": "20\u0662\u0667-Q1"},
        {"eps_basis": "whatever"},
        {"eps_estimate": "1.23456"},
        {"eps_estimate": "NaN"},
        {"currency": "EURO"},
    ],
)
async def test_bad_event_is_refused(client: AsyncClient, bad: dict[str, Any]) -> None:
    company_id = await add_company(client)
    response = await client.post(f"/api/companies/{company_id}/events", json=event(**bad))
    assert response.status_code == 422


async def test_event_needs_a_company_and_a_free_period(client: AsyncClient) -> None:
    assert (await client.post("/api/companies/999/events", json=event())).status_code == 404
    company_id = await add_company(client)
    url = f"/api/companies/{company_id}/events"
    assert (await client.post(url, json=event())).status_code == 201
    assert (await client.post(url, json=event())).status_code == 409


async def test_upcoming_leaves_out_past_reports(client: AsyncClient) -> None:
    company_id = await add_company(client)
    url = f"/api/companies/{company_id}/events"
    now = datetime.now(UTC)
    for period, at in {"2026-Q3": now - timedelta(30), "2026-Q4": now + timedelta(1)}.items():
        await client.post(url, json=event(period=period, report_at=at.isoformat()))
    upcoming = (await client.get("/api/events", params={"upcoming": True})).json()
    assert [e["period"] for e in upcoming] == ["2026-Q4"]


async def test_patch_changes_only_what_is_sent(client: AsyncClient) -> None:
    company_id = await add_company(client)
    created = (await client.post(f"/api/companies/{company_id}/events", json=event())).json()
    url = f"/api/events/{created['id']}"

    moved = await client.patch(url, json={"report_at": "2027-04-23T05:00:00Z"})
    assert moved.json()["eps_estimate"] == "1.4500"
    cleared = await client.patch(url, json={"eps_estimate": None})
    assert cleared.json()["eps_estimate"] is None
    assert cleared.json()["report_at"].startswith("2027-04-23")

    assert (await client.patch(url, json={"report_at": None})).status_code == 422
    assert (await client.patch(url, json={"period": "2027-Q2"})).status_code == 422
    assert (await client.patch("/api/events/999", json={})).status_code == 404


async def test_values_beyond_the_database_are_refused(client: AsyncClient) -> None:
    assert (await client.patch("/api/events/99999999999", json={})).status_code == 422
    assert (await client.get("/api/events", params={"offset": 10**20})).status_code == 422
    broken = rb'{"name": "\ud800", "ticker": "X", "country": "US"}'
    response = await client.post(
        "/api/companies", content=broken, headers={"content-type": "application/json"}
    )
    assert response.status_code == 422


async def test_one_report_cannot_have_two_events(client: AsyncClient) -> None:
    url = f"/api/companies/{await add_company(client)}/events"
    at = datetime(2027, 4, 22, 5, tzinfo=UTC)
    assert (await client.post(url, json=event())).status_code == 201
    for days in (-21, 21):
        near = event(period="2027-Q2", report_at=(at + timedelta(days)).isoformat())
        refused = await client.post(url, json=near)
        assert refused.status_code == 409
        assert "2027-Q1" in refused.json()["detail"]
    later = event(period="2027-Q2", report_at=(at + timedelta(days=21, seconds=1)).isoformat())
    assert (await client.post(url, json=later)).status_code == 201
    other = await add_company(client, ticker="OTH", isin=None)
    assert (await client.post(f"/api/companies/{other}/events", json=event())).status_code == 201


async def test_basis_and_currency_change_before_the_first_run_only(client: AsyncClient) -> None:
    event_id = await add_event(client)
    url = f"/api/events/{event_id}"
    changed = await client.patch(url, json={"eps_basis": "adjusted", "currency": "usd"})
    assert (changed.json()["eps_basis"], changed.json()["currency"]) == ("adjusted", "USD")
    assert changed.json()["eps_estimate"] == "1.4500"  # Entered by hand, so it stays.
    for bad in ({"eps_basis": None}, {"currency": None}, {"eps_basis": "x"}):
        assert (await client.patch(url, json=bad)).status_code == 422

    await start_run(client, event_id, "judge")
    for body in ({"eps_basis": "ifrs"}, {"currency": "EUR"}):
        assert (await client.patch(url, json=body)).status_code == 409
    # The same values are no change, so a form may send them.
    same = {"eps_basis": "adjusted", "currency": "USD", "eps_estimate": "2.0000"}
    assert (await client.patch(url, json=same)).json()["eps_estimate"] == "2.0000"


async def test_basis_stays_once_there_is_a_result(client: AsyncClient) -> None:
    event_id = await add_event(client, report_at=YESTERDAY)
    await add_result(client, event_id, EPS_RESULT)
    refused = await client.patch(f"/api/events/{event_id}", json={"eps_basis": "gaap"})
    assert refused.status_code == 409


async def test_a_currency_that_does_not_exist_is_refused(client: AsyncClient) -> None:
    url = f"/api/companies/{await add_company(client)}/events"
    for code in ("ZZZ", "qqq"):
        refused = await client.post(url, json=event(currency=code))
        assert refused.status_code == 422
        assert f"{code.upper()} is not a currency that this app knows" in refused.text
    # A German company may well report in dollars.
    added = (await client.post(url, json=event(currency="usd"))).json()
    assert added["currency"] == "USD"
    refused = await client.patch(f"/api/events/{added['id']}", json={"currency": "ZZZ"})
    assert refused.status_code == 422
    assert "ZZZ is not a currency" in refused.text


async def test_an_event_with_an_odd_currency_stays_usable(
    client: AsyncClient, app: FastAPI
) -> None:
    """Such codes were accepted once, and forecasts may stand on them."""
    event_id = await add_event(client)
    async with app.state.sessions.begin() as session:
        await session.execute(text("UPDATE earnings_events SET currency = 'ZZZ'"))
    assert (await client.get(f"/api/events/{event_id}")).json()["currency"] == "ZZZ"
    assert (await client.get("/api/events")).json()[0]["currency"] == "ZZZ"
    await report_is_out(app, event_id)
    results = f"/api/events/{event_id}/results"
    unknown = await client.post(results, json={**EPS_RESULT, "currency": "QQQ"})
    assert unknown.status_code == 422
    assert "QQQ is not a currency" in unknown.json()["detail"]
    kept = await add_result(client, event_id, {**EPS_RESULT, "currency": "ZZZ"})
    assert kept["currency"] == "ZZZ"
