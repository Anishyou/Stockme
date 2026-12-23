import time

import pytest

from stockme.sources import plain_text
from stockme.sources.html import html_to_text


async def test_a_filing_becomes_readable_text() -> None:
    html = """
    <html><head><title>10-Q</title><style>p { color: red }</style></head><body>
    <div style="Display: None"><ix:header><div>DATA DUMP</div></ix:header></div>
    <ix:hidden>MORE DATA</ix:hidden>
    <script>alert("<p>no</p>")</script>
    <p>Revenue rose&nbsp;by <b>4%</b> to
       <ix:nonFraction>1,234</ix:nonFraction> &amp; more.</p>
    <table><tr><td><p>Revenue</p></td><td>$</td><td>1,234</td></tr>
    <tr><td>Costs<br>of sales<td>$<td>(56)</tr></table>
    <p>First<p>Second<hr/>Third < fourth
    """
    assert await plain_text(html) == "\n".join(
        [
            "Revenue rose by 4% to 1,234 & more.",
            "Revenue | $ | 1,234",
            "Costs of sales | $ | (56)",
            "First",
            "Second",
            "Third < fourth",
        ]
    )


def test_a_figure_stays_under_its_period() -> None:
    # As filings lay them out: spacer columns, and headings over two columns.
    html = """
    <table>
    <tr><td></td><td></td><td colspan="2">2026</td><td></td><td colspan="2">2025</td></tr>
    <tr><td>Revenue</td><td></td><td>$</td><td>12</td><td></td><td>$</td><td>11</td></tr>
    <tr><td>One-off</td><td></td><td></td><td></td><td></td><td>$</td><td>3</td></tr>
    <tr><td>Sold</td><td></td><td>$</td><td>4</td><td></td><td></td><td></td></tr>
    </table>
    """
    assert html_to_text(html).split("\n") == [
        "| 2026 | | 2025",
        "Revenue | $ | 12 | $ | 11",
        "One-off | | | $ | 3",
        "Sold | $ | 4",
    ]


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("Just text", "Just text"),
        ("", ""),
        ("<pre>Line 1\nLine   2</pre>", "Line 1\nLine 2"),
        ("</div></td></p>a", "a"),
        ("a<!-- b -->c", "ac"),
        ("one<b> two</b> three", "one two three"),
        ("a<td colspan=0>b<td colspan=99999999999>c<td colspan=x>d", "a | b | c | d"),
        # A table inside a cell has rows and columns of its own.
        (
            "<table><tr><td>a<table><tr><td>1<td><td>2<tr><td>3<td>4</table>b<td>c</table>",
            "a\n1 | | 2\n3 | 4\nb | c",
        ),
    ],
)
def test_odd_html(html: str, text: str) -> None:
    assert html_to_text(html) == text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("$1,234<sup>1</sup> million", "$1,234 [1] million"),
        ("$1,234 <sup> 1 </sup> million", "$1,234 [1] million"),
        ("1,234<sub>2</sub>", "1,234 [2]"),
        ("1,234<sup>(1)</sup>", "1,234 (1)"),
        ("1,234<sup><a href='#n'>a</a></sup>, up", "1,234 [a], up"),
        ("the 1<sup>st</sup> and 2<SUP>ND</SUP> quarter", "the 1st and 2ND quarter"),
        ("5<sup></sup> million", "5 million"),
        ("5<sup hidden>1</sup> million", "5 million"),
        ("<p>5<sup>1</p><p>6</p>", "5 [1]\n6"),
        ("<table><tr><td>5<sup>1<td>6</table>", "5 [1] | 6"),
    ],
)
def test_raised_text_does_not_join_a_figure(html: str, text: str) -> None:
    assert html_to_text(html) == text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("a<div hidden>b<div>c</div>d</div>e", "a\ne"),
        ("a<span style='visibility : hidden'>b</span>c", "ac"),
        ("a<span style='color: red; DISPLAY: None !important;'>b</span>c", "ac"),
        ("a<p style='display:none'>b</p>c", "a\nc"),
        ("a<h2 hidden>b</h2>c", "a\nc"),
        ("a<font style='display:none'>b</font>c", "ac"),
        ("a<a hidden href='x'>b</a>c", "ac"),
        ("<ul><li>a</li><li hidden>b</li><li>c</li></ul>", "a\nc"),
        ("<table><tr><td>a</td></tr><tr hidden><td>b</td></tr></table>c", "a\nc"),
        ("<table><tr><td>a<td hidden>b<td>c<tr><td>d<td>e<td>f</table>", "a | | c\nd | e | f"),
        ("<table><tr><td>a<div hidden><table><tr><td>x</table></div>b<td>c</table>", "a b | c"),
        ("a<ix:hidden>b</ix:hidden>c", "ac"),
        ("a<br hidden>b<img hidden>c", "a\nbc"),
        # Ends that are left out: the next one of its kind or the end around it counts.
        ("<p hidden>a<p>b", "b"),
        ("<p hidden>a<div>b</div>", "b"),
        ("<ul><li hidden>a<ul><li>b</ul>c<li>d</ul>", "d"),
        ("<ul><li hidden>a</ul>b", "b"),
        ("<table><tr hidden><td>a<tr><td>b<tr><td hidden>c<td>d</table>e", "b\n| d\ne"),
        ("<table><tbody hidden><tr><td>a<tbody><tr><td>b</table>", "b"),
        ("<h1 hidden>a<h2>b</h2>", "b"),
        ("<dl><dt>a<dd hidden>b<dt>c</dl>", "a\nc"),
        ("<p><span hidden>x</p><p>visible rest</p>", "visible rest"),
        ("<div><span hidden>x</div>visible rest", "visible rest"),
        # A stray end inside a cell does not end what is around the table.
        ("<div hidden><table><tr><td></div>a</table></div>b", "b"),
        # These look like hiding, but are not.
        ("<div style='backface-visibility:hidden'>a</div>", "a"),
        ("<div style='display:none;display:block'>a</div>", "a"),
        ("<div style='overflow:hidden' aria-hidden='true'>a</div>", "a"),
    ],
)
def test_hidden_text_is_left_out(html: str, text: str) -> None:
    assert html_to_text(html) == text


@pytest.mark.parametrize(
    "html",
    [
        "<table>" + "<tr><td><p>Revenue</p></td><td>1,234</td></tr>" * 50_000 + "</table>",
        "<div>" * 100_000,
        "<b>" * 100_000 + "<li></li></i></p>" * 50_000,
        "<ul><li>" * 50_000 + "</div>" * 50_000,
        "<table>" * 50_000 + "<td>" * 50_000,
        # One row with very many columns must not widen all others.
        "<table><tr>" + "<td>x" * 100_000 + "<tr><td>x" * 100_000,
        "<sup>" * 100_000 + "x" + " \x01" * 100_000,
    ],
    ids=["rows", "open", "stray ends", "lists", "tables", "columns", "raised"],
)
def test_large_pages_take_linear_time(html: str) -> None:
    started = time.monotonic()
    html_to_text(html)
    assert time.monotonic() - started < 10
