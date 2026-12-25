"""Invented results statements, in the form in which newswires send real ones."""

FIGURES = (
    "Revenue rose to 512 million euros. Operating profit was 61 million euros, and net income 40 "
    "million euros. Earnings per share came to 1.42 euros. Free cash flow was 55 million euros.\n"
)
# Long enough for a statement, and the same in each of them.
ABOUT = "Example makes pumps, valves and pipes for water works in many countries. " * 60

SOFTER = "We expect revenue to grow in the high single digits for the full year."
FIRMER = "We expect revenue to grow by at least 8% for the full year."
PROMISE = "We will complete the share buyback of 200 million euros by December."
RISK = "A single customer now accounts for more than 10% of our order intake."


def statement(*sentences: str, wire: str = "(BUSINESS WIRE)--", company: str = "Example AG") -> str:
    return (
        f"{sentences[0] if sentences else ''}\n\nBERLIN, October 21, 2026--{wire}{company} today "
        f"announced its results.\n\n{FIGURES}\nOutlook\n" + "\n".join(sentences) + f"\n\n{ABOUT}"
    )


THIRD = "Example Reports Third Quarter 2026 Results"
SECOND = "Example Reports Second Quarter 2026 Results"
