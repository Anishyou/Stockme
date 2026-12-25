"""Which news is a company's own statement of its results, and which two are compared. All titles
and texts are invented. What the rule does with real ones is in docs/specs/039-what-changed.md."""

from datetime import UTC, datetime, timedelta

import pytest

from stockme.sources import own_reports
from stockme.sources.own_reports import (
    CUT,
    OwnReport,
    continues,
    form_of,
    is_own_statement,
    is_whole,
    pick_two,
)
from tests.statements import FIRMER, THIRD, statement

NOW = datetime(2026, 12, 24, tzinfo=UTC)
SINCE = NOW - timedelta(days=66)


@pytest.mark.parametrize(
    ("title", "company"),
    [
        (THIRD, "Example"),
        (THIRD, "Example AG"),
        ("Example AG Reports Third Quarter 2026 Results", "Example"),
        ("Example Quarterly Statement Q3 2026", "Example SE"),
        ("Example Q3 2026 Results", "Example"),
        ("Example Delivers Strong Nine-month Result and Raises 2026 Outlook", "Example"),
        ("Example: Half-Year Report 2026", "Example"),
        ("Example-Pumps announces full-year earnings", "Example Pumps Group"),
        ("Sample publishes annual report 2026", "sample"),
    ],
)
def test_own_statements(title: str, company: str) -> None:
    assert is_own_statement(title, statement(FIRMER), company)


@pytest.mark.parametrize(
    "title",
    [
        # Of others.
        "Sample Reports Third Quarter 2026 Results",
        "Exampleton Reports Third Quarter 2026 Results",
        "EXAMPLE Reports Third Quarter 2026 Results",
        "Sample, a Partner of Example, Reports Third Quarter Results",
        # Of a part of the company.
        "Example USA Reports Third Quarter 2026 Results",
        "Example Canada reports Q3 2026 sales results",
        # Written about it.
        "Example's Q3 Results: Five Things to Know",
        "Example shares climb after Q3 results",
        "Example (EXA) Q3 Earnings Top Estimates",
        "Why Example Reports Third Quarter 2026 Results Today",
        # Not the results.
        "Example to Report Third Quarter 2026 Results on October 21",
        "Example Announces Date of Third Quarter Results",
        "Example Announces Third Quarter 2026 Results Conference Call",
        "Example Reports Preliminary Third Quarter 2026 Results",
        "Example Reports September Sales Results for the Quarter",
        "Example Announces New Pump",
        "Example Reports Results of Tender Offer",
    ],
)
def test_other_titles(title: str) -> None:
    assert not is_own_statement(title, statement(FIRMER), "Example")


@pytest.mark.parametrize(
    "wire",
    [
        *("(BUSINESS WIRE)--", "/PRNewswire/ -- ", "(GLOBE NEWSWIRE) -- ", "/CNW/ - "),
        *("(ACCESS Newswire) ", "EQS-News: "),
    ],
)
def test_the_marks_of_newswires(wire: str) -> None:
    assert is_own_statement(THIRD, statement(FIRMER, wire=wire), "Example")


def test_a_text_has_to_look_like_a_statement() -> None:
    whole = statement(FIRMER)
    assert not is_own_statement(THIRD, statement(FIRMER, wire="Invented Daily "), "Example")
    # An article can name a newswire as its source at the end.
    assert not is_own_statement(THIRD, "x " * 1500 + whole, "Example")
    assert not is_own_statement(THIRD, whole[:3000], "Example")
    assert not is_own_statement(THIRD, "(BUSINESS WIRE) " + "A new pump. " * 500, "Example")


def test_a_text_that_was_cut_is_not_whole() -> None:
    assert is_whole(statement(FIRMER))
    assert not is_whole(statement(FIRMER) + CUT)
    assert not is_whole(statement(FIRMER) + "\n\nContinue Reading")


def test_only_more_of_the_same_text_continues_it() -> None:
    whole = statement(FIRMER)
    cut = whole[:4000].rstrip() + CUT
    assert continues(whole, cut)
    assert not continues(whole.replace("pumps", "pipes"), cut)
    assert continues(whole + " And more.", whole.replace("\n\n", "\n"))
    # Nothing may be gone.
    assert not continues(whole, whole + " And more.")


def report(number: int, days_ago: float, form: str = "statement", whole: bool = True) -> OwnReport:
    return OwnReport((number,), form, NOW - timedelta(days=days_ago), whole)


def picked(*reports: OwnReport) -> tuple[int, int] | str:
    two = pick_two(reports, SINCE)
    return two if isinstance(two, str) else (two[0].documents[0], two[1].documents[0])


def test_two_neighbours_are_compared() -> None:
    assert picked(report(2, 155), report(1, 64), report(3, 245)) == (1, 2)
    # A copy or a correction within days is the same report once more.
    assert picked(report(1, 60), report(2, 64), report(3, 155)) == (1, 3)
    # After an annual report in March the next one can come in April.
    assert picked(report(1, 5), report(2, 50)) == (1, 2)


def test_like_is_compared_with_like() -> None:
    assert picked(report(1, 5, "a"), report(2, 64, "b"), report(3, 100, "a")) == (1, 3)
    # Of two forms, the one that has two.
    assert picked(report(1, 5, "a"), report(2, 20, "b"), report(3, 110, "b")) == (2, 3)
    assert picked(report(1, 5, "a"), report(2, 95, "b")) == own_reports.ONLY_ONE_OF_ITS_KIND


def test_there_is_often_nothing_to_compare() -> None:
    assert picked() == own_reports.NONE_STORED
    # The newest one is that of the quarter before, so the run is about a later one.
    assert picked(report(1, 70), report(2, 160)) == own_reports.NONE_STORED
    assert picked(report(1, 5)) == own_reports.ONLY_ONE
    assert picked(report(1, 5), report(2, 35), report(3, 95)) == (
        "The two newest stored reports of this company are 30 days apart. That is too close "
        "together for two quarters in a row"
    )
    assert "182 days apart. That is too far apart" in picked(report(1, 5), report(2, 187))
    assert picked(report(1, 5), report(2, 95, whole=False)) == own_reports.NOT_WHOLE


def test_the_form_of_a_filing_has_no_dates() -> None:
    assert form_of("10-Q for Q3 2026") == form_of("10-Q for Q2 2026")
    assert form_of("Interim report, nine months") == form_of("Interim Report: first six months")
    assert form_of("Annual report 2025") != form_of("Quarterly report 2026")
