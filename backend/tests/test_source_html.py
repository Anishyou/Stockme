import time

import pytest

from stockme.sources import plain_text
from stockme.sources.html import html_to_text


async def test_a_filing_becomes_readable_text() -> None:
    html = """
    <html><head><title>10-Q</title><style>p { color: red }</style></head><body>
    <div style="Display: None"><ix:header><div>DATA DUMP</div></ix:header></div>
    <script>alert("<p>no</p>")</script>
    <p>Revenue rose&nbsp;by <b>4%</b> to
       <ix:nonFraction>1,234</ix:nonFraction> &amp; more.</p>
    <table><tr><td><p>Revenue</p></td><td></td><td>$</td><td>1,234</td></tr>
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


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("Just text", "Just text"),
        ("", ""),
        ("<pre>Line 1\nLine   2</pre>", "Line 1\nLine 2"),
        ("a<div hidden>b<div>c</div>d</div>e", "a\ne"),
        ("a<span style='visibility : hidden'>b</span>c", "ac"),
        # An end that never comes must not take the rest with it.
        ("<p hidden>a<p>b", "a\nb"),
        ("</div></td></p>a", "a"),
        ("a<!-- b -->c", "ac"),
        ("one<b> two</b> three", "one two three"),
    ],
)
def test_odd_html(html: str, text: str) -> None:
    assert html_to_text(html) == text


def test_large_pages_take_linear_time() -> None:
    row = "<tr><td><p>Revenue</p></td><td>1,234</td></tr>"
    started = time.monotonic()
    text = html_to_text(f"<table>{row * 50_000}</table>" + "<div>" * 50_000)
    assert text.count("Revenue | 1,234") == 50_000
    assert time.monotonic() - started < 20
