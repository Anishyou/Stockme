import time

import pytest

from stockme.sources import html as html_module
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


def test_cells_over_several_rows_keep_their_columns() -> None:
    html = """
    <table>
    <tr><td rowspan=2>In millions</td><td colspan=2>Three months</td><td colspan=2>Nine months</td>
    <td rowspan=2>Change</td></tr>
    <tr><td>2026</td><td>2025</td><td>2026</td><td>2025</td></tr>
    <tr><td>Revenue</td><td>12</td><td>11</td><td>36</td><td>33</td><td>9%</td></tr>
    </table>
    """
    assert html_to_text(html).split("\n") == [
        "In millions | Three months | | Nine months | | Change",
        "| 2026 | 2025 | 2026 | 2025",
        "Revenue | 12 | 11 | 36 | 33 | 9%",
    ]


@pytest.mark.parametrize(
    ("rows", "text"),
    [
        # Three rows, then the column is free again.
        ("<tr><td rowspan=3>a<td>b<tr><td>c<tr><td>d<tr><td>e<td>f", "a | b\n| c\n| d\ne | f"),
        ("<tr><td>a<td rowspan=2 colspan=2>b<td>c<tr><td>d<td>e", "a | b | c\nd | | e"),
        ("<tr><td rowspan=2>a<td rowspan=2>b<td>c<tr><td>d", "a | b | c\n| | d"),
        # A row without cells counts, one that is not displayed does not.
        ("<tr><td rowspan=2>a<td>b<tr></tr><tr><td>c<td>d", "a | b\nc | d"),
        ("<tr><td rowspan=2>a<td>b<tr hidden><td>x<tr><td>c<tr><td>d", "a | b\n| c\nd"),
        ("<tr><td>a<td hidden rowspan=2>x<td>b<tr><td>c<td>d", "a | b\nc | d"),
        # It ends with its group of rows, whether or not the end is written.
        ("<thead><tr><td rowspan=9>a<td>b</thead><tr><td>c<td>d", "a | b\nc | d"),
        ("<tr><td rowspan=9>a<td>b<tbody><tr><td>c<td>d", "a | b\nc | d"),
        ("<tr><td rowspan=0>a<td>b<tr><td>c<tbody><tr><td>d<td>e", "a | b\n| c\nd | e"),
        *(
            (f"<tr><td rowspan={odd}>a<td>b<tr><td>c<td>d", "a | b\nc | d")
            for odd in ("x", "-2", "''", "1", "1.5")
        ),
        (f"<tr><td rowspan={'9' * 5000}>a<td>b<tr><td>c", "a | b\n| c"),
        # A wide cell that runs into a taken column, which is a mistake in the page.
        ("<tr><td>a<td rowspan=2>b<td>c<tr><td colspan=2>d<td>e", "a | b | c\nd | | e"),
        # The table inside has columns of its own, and does not disturb those around it.
        (
            "<tr><td rowspan=2>a<td>b<table><tr><td rowspan=2>1<td>2<tr><td>3</table>"
            "<td>c<tr><td>d<td>e",
            "a | b\n1 | 2\n| 3\n| | c\n| d | e",
        ),
    ],
)
def test_odd_rowspans(rows: str, text: str) -> None:
    assert html_to_text(f"<table>{rows}</table>") == text


def test_a_page_cannot_unfold_into_endless_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(html_module, "MOST_TEXT", 1000)
    wide = "<tr>" + "<td>x" * 100 + "<tr><td colspan=99><td>x" * 1000
    text = html_to_text(f"<table>{wide}</table>")
    assert len(text) < 1100
    assert text.endswith("\n[The rest of this page is left out: it is too long]")
    assert html_to_text("x" * 1000) == "x" * 1000


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("Just text", "Just text"),
        ("", ""),
        ("<pre>Line 1\nLine   2</pre>", "Line 1\nLine 2"),
        ("</div></td></p>a", "a"),
        ("a<!-- b -->c", "ac"),
        ("one<b> two</b> three", "one two three"),
        ("a<td colspan=0>b<td colspan=99999999999>c<td colspan=x>d", "a\nb | c | d"),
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
        # Raised by a style, as most programs that write filings do it.
        ("$1,234<span style='vertical-align:super'>1</span>", "$1,234 [1]"),
        ("$1,234<font style='vertical-align: text-top'>1</font>", "$1,234 [1]"),
        ("$1,234<span style='vertical-align:-20%'>1</span>", "$1,234 [1]"),
        (
            "$5.2<span style='position:relative;top:-3.5pt;vertical-align:baseline'>2</span> bn",
            "$5.2 [2] bn",
        ),
        ("$5.2<b style='position:relative;bottom:.3em'>2</b> bn", "$5.2 [2] bn"),
        ("$5.2<span style='position:relative;top:0pt'>2</span> bn", "$5.22 bn"),
        ("$5.2<span style='position:relative;top:auto'>2</span> bn", "$5.22 bn"),
        ("$5.2<span style='top:-3pt'>2</span> bn", "$5.22 bn"),
        ("$5.2<span style='vertical-align:0px'>2</span> bn", "$5.22 bn"),
        *(
            (f"<table><tr><td style='vertical-align:{value}'>5<td>6</table>", "5 | 6")
            for value in ("top", "middle", "bottom", "baseline", "super", "2pt")
        ),
        ("5<span style='vertical-align:middle'>6</span>", "56"),
        ("<p style='position:relative;top:3pt'>5</p>", "5"),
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
        ("<table><tr><td>a<td hidden>b<td>c<tr><td>d<td>e<td>f</table>", "a | c\nd | e | f"),
        (
            "<table><tr><td>a<td style='visibility:hidden'>b<td>c<tr><td>d<td>e<td>f</table>",
            "a | | c\nd | e | f",
        ),
        (
            "<table><tr><td>In millions<td style='display:none'><td>2026<td>2025"
            "<tr><td>Revenue<td>12<td>11</table>",
            "In millions | 2026 | 2025\nRevenue | 12 | 11",
        ),
        (  # A row without its own tag starts at the first column as well.
            "<table><tr><td>In millions<td>2026<td>2025</tr><tr><td>Assets</tr>"
            "<td>Cash<td>3<td>4</tr></table>",
            "In millions | 2026 | 2025\nAssets\nCash | 3 | 4",
        ),
        ("<table><thead><td>a<td>b</thead><tbody><td>c<td>d</table>", "a | b\nc | d"),
        ("a<span hidden style='display:inline'>b</span>c", "abc"),
        ("<table><tr><td>a<div hidden><table><tr><td>x</table></div>b<td>c</table>", "a b | c"),
        ("a<ix:hidden>b</ix:hidden>c", "ac"),
        ("a<br hidden>b<img hidden>c", "a\nbc"),
        # Ends that are left out: the next one of its kind or the end around it counts.
        ("<p hidden>a<p>b", "b"),
        ("<p hidden>a<div>b</div>", "b"),
        ("<ul><li hidden>a<ul><li>b</ul>c<li>d</ul>", "d"),
        ("<ul><li hidden>a</ul>b", "b"),
        ("<table><tr hidden><td>a<tr><td>b<tr><td hidden>c<td>d</table>e", "b\nd\ne"),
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
        "<table>" + ("<tr>" + "<td rowspan=100>x<td rowspan=99>x" * 100) * 500,
        "<table>" + "<td rowspan=100>x<td rowspan=99>x" * 10_000 + "<tr><td>x" * 100,
        "<sup>" * 100_000 + "x" + " \x01" * 100_000,
    ],
    ids=[
        "rows",
        "open",
        "stray ends",
        "lists",
        "tables",
        "columns",
        "high",
        "high and wide",
        "raised",
    ],
)
def test_large_pages_take_linear_time(html: str) -> None:
    started = time.monotonic()
    html_to_text(html)
    assert time.monotonic() - started < 10
