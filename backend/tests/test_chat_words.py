"""What the chat makes of a message, without a database."""

import asyncio
import time
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from itertools import groupby
from pathlib import Path

import pytest

from stockme.api.schemas import LineupIn
from stockme.chat.catalogue import CompanyEntry, Report
from stockme.chat.companies import find_companies
from stockme.chat.desk import Answer, Desk
from stockme.chat.lineup import MOST_AGENTS, Defaults
from stockme.chat.models import in_full
from stockme.chat.phrases import dollars
from stockme.chat.topic import About
from stockme.chat.understand import Refused
from stockme.chat.words import ORDINARY, tokenize
from stockme.config import Settings
from stockme.models import Company, Country, EarningsEvent, Horizon, Role, SubjectKind
from stockme.providers import Prices, Rate
from stockme.sources.documents import Choice

COMPANIES = [
    CompanyEntry(number, *company)
    for number, company in enumerate(
        [
            ("SAP SE", "SAP", "DE"),
            ("Deutsche Telekom AG", "DTE", "DE"),
            ("Deutsche Bank AG", "DBK", "DE"),
            ("Münchener Rück AG", "MUV2", "DE"),
            ("Siemens AG", "SIE", "DE"),
            ("Siemens Energy AG", "ENR", "DE"),
            ("Bayerische Motoren Werke AG", "BMW", "DE"),
            ("Mercedes-Benz Group AG", "MBG", "DE"),
            ("E.ON SE", "EOAN", "DE"),
            ("1&1 AG", "1U1", "DE"),
            ("Merck KGaA", "MRK", "DE"),
            ("Merck & Co., Inc.", "MRK", "US"),
            ("The Allstate Corporation", "ALL", "US"),
            ("Gartner, Inc.", "IT", "US"),
            ("Agilent Technologies, Inc.", "A", "US"),
            ("ON Semiconductor Corporation", "ON", "US"),
            ("On Holding AG", "ONON", "US"),
            ("Deere & Company", "DE", "US"),
            ("News Corporation", "NWSA", "US"),
            ("AT&T Inc.", "T", "US"),
            ("Aon plc", "AON", "US"),
            ("Amazon.com, Inc.", "AMZN", "US"),
            ("McDonald's Corporation", "MCD", "US"),
            ("Procter & Gamble Company", "PG", "US"),
            ("Berkshire Hathaway Inc.", "BRK-B", "US"),
        ]
    )
]
# As in backend/stockme/starter.py, for the conversations in chat_messages.txt.
STARTER = [
    CompanyEntry(number, *company)
    for number, company in enumerate(
        [
            ("Microsoft", "MSFT", "US"),
            ("SAP", "SAP", "DE"),
            ("United Parcel Service", "UPS", "US"),
            ("DHL", "DHL", "DE"),
            ("General Motors", "GM", "US"),
            ("Mercedes-Benz Group", "MBG", "DE"),
            ("Texas Instruments", "TXN", "US"),
            ("Infineon", "IFX", "DE"),
            ("Dow", "DOW", "US"),
            ("BASF", "BAS", "DE"),
            ("Pfizer", "PFE", "US"),
            ("Bayer", "BAYN", "DE"),
            ("Verizon", "VZ", "US"),
            ("Deutsche Telekom", "DTE", "DE"),
            ("Travelers", "TRV", "US"),
            ("Allianz", "ALV", "DE"),
            ("JPMorgan Chase", "JPM", "US"),
            ("Deutsche Bank", "DBK", "DE"),
            ("Columbia Sportswear", "COLM", "US"),
            ("adidas", "ADS", "DE"),
        ]
    )
]
DEFAULTS = Defaults(Settings())
# Of saved teams. Two are the same model through two services.
SAVED = (
    *("openrouter:vendor/opus-5-6", "openrouter:vendor/sonnet-5-6", "fake:opus"),
    *("openrouter:vendor/gemini-3-pro", "anthropic:gemini-3-pro", "openrouter:vendor/gpt-4"),
)
REPORTS, SHARES = About(), About(SubjectKind.PRICE)
UNCHANGED = "nothing has changed"


class Shelf:
    """The catalogue without a database. Every company has a report ahead."""

    def __init__(self, companies: Sequence[CompanyEntry]) -> None:
        self.entries = {company.id: company for company in companies}

    async def companies(self) -> Sequence[CompanyEntry]:
        return list(self.entries.values())

    async def next_report(self, company_id: int) -> EarningsEvent:
        entry = self.entries[company_id]
        event = EarningsEvent(
            id=company_id,
            company_id=company_id,
            period="2027-Q1",
            report_at=datetime(2027, 2, 1, tzinfo=UTC),
            eps_estimate=Decimal("1.45"),
            eps_basis="ifrs",
            currency="EUR",
        )
        event.company = Company(
            id=entry.id, name=entry.name, ticker=entry.ticker, country=Country(entry.country)
        )
        return event

    async def models(self) -> Sequence[str]:
        return SAVED

    async def has_current_close(self, company_id: int) -> bool:
        return self.entries[company_id].ticker != "DHL"

    async def report(self, event_id: int) -> Report:
        return Report(await self.next_report(event_id), ahead=True)

    async def stored_documents(self, company_id: int) -> Choice:
        return Choice(company_id, datetime(2026, 11, 1, tzinfo=UTC), [], [])


async def ask_prices(model: str) -> Prices:
    return Prices(Rate(Decimal(0), Decimal(0)), Rate(Decimal(0), Decimal(0)))


async def no_refusal(_: EarningsEvent, __: Collection[str]) -> None:
    """As if no report was out and the monthly budget had room for everything."""


async def nothing_to_say(*_: object) -> None:
    """As if every run was free and the first of its lineup."""


def say(
    *messages: str,
    companies: Sequence[CompanyEntry] = STARTER,
    lineup: LineupIn | None = None,
    page: About = REPORTS,
) -> Answer:
    """The answer to the last message. Each one goes on with the draft of the one before."""
    desk = Desk(
        Shelf(companies),  # type: ignore[arg-type]
        ask_prices,
        no_refusal,
        nothing_to_say,
        {"fake", "openrouter"},
        DEFAULTS,
        Decimal(2),
    )
    event_id = None
    for message in messages:
        before = lineup, event_id, page
        answer = asyncio.run(desk.answer(message, lineup, event_id, [], page))
        lineup, event_id = answer.lineup, None if answer.event is None else answer.event.id
        page = answer.about
        if UNCHANGED in answer.reply:
            assert (lineup, event_id) == (before[0] or DEFAULTS.lineup(), before[1])
            assert page.kind == before[2].kind
            assert page.horizon == before[2].horizon
            assert event_id is not None or page == before[2]
    return answer


def models(lineup: LineupIn, role: Role) -> list[str]:
    return [agent.model for agent in lineup.agents if agent.role is role]


def counts(answer: Answer) -> str:
    return ",".join(str(len(models(answer.lineup, role))) for role in Role)


def summary(answer: Answer) -> str:
    """Such as "SAP 1,1,1,1,1,1,5 bull=fake:x", with the models that are not the usual ones."""
    if UNCHANGED in answer.reply:
        return "no"
    said = [answer.event.company.ticker if answer.event else "-", counts(answer)]
    if answer.about.kind is SubjectKind.PRICE:
        tickers = {company.id: company.ticker for company in STARTER}
        named = tickers.get(answer.about.company_id or -1, "-")
        said[:1] = [named, "share", answer.about.horizon]
    for role in Role:
        used, usual = models(answer.lineup, role), DEFAULTS.models(role)
        if used != [usual[place % len(usual)] for place in range(len(used))]:
            runs = [(model, len(list(run))) for model, run in groupby(used)]
            said.append(
                f"{role}=" + "+".join(f"{model}*{n}" if n > 1 else model for model, n in runs)
            )
    return " ".join(said)


def table() -> list[tuple[str, str]]:
    lines = Path(__file__).with_name("chat_messages.txt").read_text().splitlines()
    pairs = [line.split(" => ") for line in lines if line and not line.startswith("# ")]
    return [(conversation, expected) for conversation, expected in pairs]


@pytest.mark.parametrize(("conversation", "expected"), table())
def test_conversations(conversation: str, expected: str) -> None:
    assert summary(say(*conversation.split(" >> "))) == expected


def named(message: str) -> list[list[str]]:
    """The tickers and countries of the candidates, for each place that names a company."""
    found = find_companies(tokenize(message), COMPANIES)
    return [[f"{c.ticker} {c.country}" for c in mention.candidates] for mention in found.mentions]


@pytest.mark.parametrize(
    ("message", "company"),
    [
        ("Research SAP with 5 judges", "SAP DE"),
        ("research sap", "SAP DE"),
        ("What about SAP's earnings?", "SAP DE"),
        ("SAP SE.", "SAP DE"),
        ("deutsche telekom before it reports", "DTE DE"),
        ("Münchener Rück", "MUV2 DE"),
        ("muenchener rueck", "MUV2 DE"),
        ("Munchener Ruck", "MUV2 DE"),
        ("MUV2, please", "MUV2 DE"),
        ("siemens", "SIE DE"),
        ("siemens energy", "ENR DE"),
        ("BMW AG", "BMW DE"),
        ("eon", "EOAN DE"),
        ("E.ON", "EOAN DE"),
        ("mercedes", "MBG DE"),
        ("1&1 AG with 3 judges", "1U1 DE"),
        ("at&t", "T US"),
        ("aon", "AON US"),
        ("Amazon", "AMZN US"),
        ("amazon.com", "AMZN US"),
        ("mcdonalds", "MCD US"),
        ("procter and gamble", "PG US"),
        ("BRK-B", "BRK-B US"),
        ("$ALL with 3 judges", "ALL US"),
        ("$it", "IT US"),
        ("on semiconductor", "ON US"),
        ("on holding", "ONON US"),
        ("News Corp without news", "NWSA US"),
        ("Merck KGaA", "MRK DE"),
        ("merck & co", "MRK US"),
        ("Merck US", "MRK US"),
        ("the german merck", "MRK DE"),
        ("SAP DE", "SAP DE"),
    ],
)
def test_companies_are_found_the_way_people_write_them(message: str, company: str) -> None:
    assert named(message) == [[company]]


@pytest.mark.parametrize(
    "message",
    [
        "use all agents, it is a test on news",
        "Use ALL agents. IT is ON a budget, A bull and I",
        "a bull on fake:steady",
        "put a on hold",
        "the news analyst and 1 bull and 1 bear",
        "aapl",
        "",
    ],
)
def test_ordinary_words_name_no_company(message: str) -> None:
    assert named(message) == []


def test_every_ordinary_word_is_safe_even_in_capitals() -> None:
    listed = [
        CompanyEntry(number, f"Company {number}", word.upper(), "US")
        for number, word in enumerate(sorted(ORDINARY))
    ]
    for word in ORDINARY:
        assert not find_companies(tokenize(f"Try {word.upper()} now"), listed).mentions


def test_what_is_written_alike_stays_open() -> None:
    assert named("merck") == [["MRK DE", "MRK US"]]
    assert named("MRK") == [["MRK DE", "MRK US"]]
    assert named("Deutsche") == [["DTE DE", "DBK DE"]]
    assert named("SAP and Siemens") == [["SAP DE"], ["SIE DE"]]


def test_a_name_counts_more_than_a_ticker_at_its_beginning() -> None:
    listed = [
        CompanyEntry(1, "adidas", "ADS", "DE"),
        CompanyEntry(2, "ADS Environmental Works", "WMS", "US"),
    ]
    for message, number in (("ADS Environmental Works", 2), ("ADS", 1)):
        event = say(message, companies=listed).event
        assert event is not None
        assert event.company_id == number


def test_a_name_that_only_begins_like_a_known_one_is_asked_about() -> None:
    for message, close in (
        ("Research General Electric", "General Motors (GM, US)"),
        ("United Airlines with 3 judges", "United Parcel Service (UPS, US)"),
    ):
        answer = say(message)
        assert answer.event is None
        assert f"Did you mean {close}?" in answer.reply
    assert 'I took "Columbia" for Columbia Sportswear (COLM, US).' in say("Columbia").reply


def test_what_makes_a_tie_clear_is_only_said_if_it_does() -> None:
    twins = [CompanyEntry(1, "Acme SE", "ACM", "DE"), CompanyEntry(2, "Acme Inc.", "ACM", "US")]
    unclear = say("research acme", companies=twins)
    assert 'Please write "acme US" or "acme DE".' in unclear.reply
    for country, number in (("DE", 1), ("US", 2)):
        event = say(f"acme {country}", companies=twins).event
        assert event is not None
        assert event.company_id == number
    assert "full name or the ticker" in say("Deutsche").reply


def test_a_follow_up_that_changes_the_company_says_so() -> None:
    answer = say("SAP", "columbia with 3 judges")
    assert 'I took "columbia" for Columbia Sportswear (COLM, US).' in answer.reply
    assert "This is now about Columbia Sportswear, not SAP." in answer.reply


def test_the_reply_says_what_is_different() -> None:
    assert "This is the usual team." in say("SAP with 5 judges").reply
    first = say("SAP, no news, 2 judges on fake:a and 1 judge on fake:b").reply
    assert (
        "Different from the usual team: no news analyst, 3 judges instead of 5 and judges: "
        "2 on fake:a and 1 on fake:b."
    ) in first
    assert "Changed: 7 judges instead of 5." in say("SAP", "7 judges").reply
    assert "The agents stay as they are." in say("SAP", "5 judges").reply
    alone = "SAP, no news analyst"
    assert "Changed: 2 news analysts on fake:a instead of none." in (
        say(alone, "2 news analysts on fake:a").reply
    )
    assert "Changed: 3 news analysts instead of none: 2 on fake:a and 1 on fake:b." in (
        say(alone, "2 news analysts on fake:a and 1 news analyst on fake:b").reply
    )


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("all but the bear", 'whom "but" leaves out'),
        ("use fake:a for all but 2 judges", 'whom "but" leaves out'),
        ("add a bull, 7 judges", 'Write "use 7 judges" or "add 7 judges".'),
        ("remove news 2 judges", 'Write "use 2 judges" or "remove 2 judges".'),
        ("and a bear", 'Write "use a bear" or "add a bear".'),
        ("only 3 judges", 'Write "3 judges" if the others stay, or "3 judges and nobody else"'),
        ("just one judge", 'Write "one judge" if the others stay, or "one judge and nobody else"'),
        ("without bull, bear", 'Write "with bear" or "no bear", and in a list put "and"'),
        ("2 bulls bears", 'put "and" between the roles'),
        ("add a bear, the rest on fake:b", "or the other bears as well?"),
        ("remove all judges", 'You can write "remove 4 judges"'),
        ("judges 7 bears 2", '"judges 7 bears 2"'),
        ("do not add a bear", 'To leave a role out, write "no bear".'),
        ("what does fake:x cost?", "cannot answer questions"),
        ("0 judges", "at least one judge"),
        (f"{'9' * 1900} judges", "up to 1,000 agents, not a million or more"),
        ("600 bulls and 600 bears", "up to 1,000 agents, not 1,209"),
        ("999 judges", "up to 1,000 agents, not 1,005"),
        ("5000 judges", "up to 1,000 agents, not 5,000"),
        ("remove 9 judges", "cannot remove 9 of 5 judges"),
        ("two analysts", "four kinds of analysts"),
        ("bull on fake:a and fake:b", "1 bull cannot use 2 models"),
        ("3 judges on fake:x", "5 judges now"),
        ("gpt:4 for the judges", "provider:model"),
        ("https://evil.example/x for the judges", "provider:model"),
        ("1 bull " * 50, "too much at once"),
    ],
)
def test_a_refusal_names_what_is_in_the_way(message: str, words: str) -> None:
    reply = say("SAP", message).reply
    refusal, _, rest = reply.partition(UNCHANGED)
    assert words in refusal
    assert rest == "."
    assert len(refusal) < 260
    # What is in the way comes first, and what has not changed is not told again.
    assert reply.startswith(refusal)


@pytest.mark.parametrize(
    ("message", "hint"),
    [
        ("double the judges", ""),
        ("a\u202eb\x07c", ""),
        ("judges on anthropic/claude-sonnet-4.5", '"openrouter:vendor/model"'),
    ],
)
def test_what_is_not_understood_gets_one_sentence_with_an_example(message: str, hint: str) -> None:
    reply = say("SAP", message).reply
    said = 'I did not get that, so nothing has changed: try something like "use 7 judges".'
    assert reply.startswith(said)
    assert hint in reply
    if not hint:
        assert reply == said
    assert UNCHANGED not in say("SAP", "use 7 judges").reply


OPUS = "openrouter:vendor/opus-5-6"


@pytest.mark.parametrize(
    ("message", "model", "who"),
    [
        ("use opus for the judges", "vendor/opus-5-6", "judge"),
        ("use Opus 5.6 for the judges", "vendor/opus-5-6", "judge"),
        ("judges on gpt-4", "vendor/gpt-4", "judge"),
        ("GPT 4 for everyone", "vendor/gpt-4", "all"),
        ("use opus", "vendor/opus-5-6", "all"),
        ("sonnet for the judges", "vendor/sonnet-5-6", "judge"),
    ],
)
def test_a_model_can_be_named_as_people_call_it(message: str, model: str, who: str) -> None:
    agents = say("SAP", message).lineup.agents
    named = {agent.role.value for agent in agents if agent.model == f"openrouter:{model}"}
    assert named == ({"judge"} if who == "judge" else {agent.role.value for agent in agents})


@pytest.mark.parametrize(
    ("message", "reply"),
    [
        ("use grok for the judges", 'I know no model called "grok" here, only anthropic:gemini-3'),
        # Another version is another model, also one that has a number in common.
        *(
            (f"use opus {version}", f'I know no model called "opus {version}" here, only {OPUS}. ')
            for version in ("4.1", "5", "6", "6.5", "56", "5.6.1", "2025")
        ),
        (
            "use gemini for the judges",
            '"gemini" could be "anthropic:gemini-3-pro" or "openrouter:vendor/gemini-3-pro".',
        ),
    ],
)
def test_no_model_is_guessed(message: str, reply: str) -> None:
    said = say("SAP in a week", message, page=SHARES).reply
    assert said.startswith(reply)
    assert UNCHANGED in said


@pytest.mark.parametrize(
    ("named", "model"),
    [
        ("haiku 4.5", "anthropic:claude-haiku-4-5-20251001"),  # Nobody has to say its day.
        ("claude haiku 5.5", "anthropic:claude-haiku-5-5"),
        ("gpt 5", "openrouter:openai/gpt-5"),
        ("gpt-5.2 mini", "openrouter:openai/gpt-5.2-mini"),
        ("gpt 4", None),  # Not the 4o.
        ("haiku 5", None),
        ("haiku 5.4", None),
        ("haiku", None),  # There are two.
    ],
)
def test_the_version_of_a_model_is_compared_in_order(named: str, model: str | None) -> None:
    known = [
        *("anthropic:claude-haiku-4-5-20251001", "anthropic:claude-haiku-5-5"),
        *("openrouter:openai/gpt-5", "openrouter:openai/gpt-5.2-mini", "openrouter:openai/gpt-4o"),
    ]
    if model:
        assert in_full(f"use {named}, 5 judges", known, []) == f"use {model}, 5 judges"
    else:
        with pytest.raises(Refused):
            in_full(f"use {named}, 5 judges", known, [])


def test_the_example_works_without_a_company() -> None:
    reply = say("double the judges").reply
    assert 'try something like "use 7 judges".' in reply
    assert UNCHANGED not in say("use 7 judges").reply
    unknown = "If you mean a company, I do not know it."
    assert unknown in say("research Unknown Corp").reply
    for message in ("Unknown earnings", "what about Unknown", "Unknown in a month"):
        assert unknown in say("SAP", message).reply
    assert unknown not in say("SAP", "asdf").reply


@pytest.mark.parametrize(
    ("message", "page", "expected"),
    [
        ("SAP in a month with 9 judges", REPORTS, "SAP share month 1,1,1,1,1,1,9"),
        ("will SAP go up in three months", REPORTS, "SAP share quarter 1,1,1,1,1,1,5"),
        ("Will SAP go up in 3 months with 9 judges?", REPORTS, "SAP share quarter 1,1,1,1,1,1,9"),
        ("research SAP in a week", REPORTS, "SAP share week 1,1,1,1,1,1,5"),
        ("9 judges for SAP in a month, no news", REPORTS, "SAP share month 1,0,1,1,1,1,9"),
        ("will the SAP share go up?", REPORTS, "SAP share week 1,1,1,1,1,1,5"),
        ("Is SAP's share price going up over the next month?", REPORTS, "SAP share month"),
        ("forecast whether SAP goes up next week", REPORTS, "SAP share week 1,1,1,1,1,1,5"),
        ("SAP price next week", REPORTS, "SAP share week 1,1,1,1,1,1,5"),
        ("Siemens earnings", SHARES, "SIE 1,1,1,1,1,1,5"),
        ("will Siemens beat its estimate?", SHARES, "SIE 1,1,1,1,1,1,5"),
        ("research Siemens before it reports", SHARES, "SIE 1,1,1,1,1,1,5"),
        # It does not say which question it means, so the one on the page stays.
        ("SAP", REPORTS, "SAP 1,1,1,1,1,1,5"),
        ("SAP", SHARES, "SAP share week 1,1,1,1,1,1,5"),
        ("SAP stock with 3 judges", SHARES, "SAP share week 1,1,1,1,1,1,3"),
        (
            "use 7 judges",
            About(SubjectKind.PRICE, 1, Horizon.MONTH),
            "SAP share month 1,1,1,1,1,1,7",
        ),
        # The company of the page stays as well.
        ("in three months", About(SubjectKind.PRICE, 1), "SAP share quarter 1,1,1,1,1,1,5"),
        ("what about in a month?", About(SubjectKind.PRICE, 1), "SAP share month 1,1,1,1,1,1,5"),
        ("will it go up in a month", About(company_id=1), "SAP share month 1,1,1,1,1,1,5"),
        ("will it go up?", About(company_id=1), "SAP share week 1,1,1,1,1,1,5"),
        ("share price instead", About(company_id=1), "SAP share week 1,1,1,1,1,1,5"),
        ("earnings instead", About(SubjectKind.PRICE, 1), "SAP 1,1,1,1,1,1,5"),
        # Words that a share is asked about with do not get in the way of the team.
        ("add 2 judges this week", REPORTS, "- 1,1,1,1,1,1,7"),
        ("add 2 judges this week", SHARES, "- share week 1,1,1,1,1,1,7"),
        ("in a month", SHARES, "- share month 1,1,1,1,1,1,5"),
    ],
)
def test_a_message_says_what_to_forecast(message: str, page: About, expected: str) -> None:
    listed = [*STARTER, CompanyEntry(99, "Siemens", "SIE", "DE")]
    assert summary(say(message, companies=listed, page=page)).startswith(expected)


def test_a_share_and_a_report_follow_each_other() -> None:
    assert summary(say("SAP with 3 judges", "in a month")) == "SAP share month 1,1,1,1,1,1,3"
    assert summary(say("SAP in a month", "7 judges", "earnings")) == "SAP 1,1,1,1,1,1,7"
    assert summary(say("SAP in a month", "BASF")) == "BAS share month 1,1,1,1,1,1,5"


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("SAP in 2 weeks", "a week, a month or three months ahead"),
        ("SAP in a year", "a week, a month or three months ahead"),
        ("SAP tomorrow", "a week, a month or three months ahead"),
        ("SAP in a week or in a month", "so which one?"),
        ("SAP earnings in a month", 'Write for example "SAP earnings" or "SAP in a month".'),
        ("SAP and BASF in a month", "which one?"),
        ("what will SAP do in a month?", "cannot answer questions"),
        ("SAP above 200 in a month", "did not get that"),
        ("SAP not in a month", "did not"),
        ("let the judges go up to 7", "did not get that"),
        # Without a company, a span or a whole question, this can be about the run as well.
        ("is the price ok?", "cannot answer questions"),
        ("is the share price ok?", "cannot answer questions"),
        ("price", "did not get that"),
        ("climb", "did not get that"),
        ("be up", "did not get that"),
    ],
)
def test_an_unclear_question_about_a_share_changes_nothing(message: str, words: str) -> None:
    for page in (REPORTS, SHARES):
        said = say(message, page=page)
        assert words in said.reply
        assert UNCHANGED in said.reply
        assert said.event is None
        assert said.about == page


def test_next_quarter_is_a_report_or_three_months() -> None:
    assert summary(say("SAP next quarter")) == "SAP 1,1,1,1,1,1,5"
    assert summary(say("SAP in the next quarter")) == "SAP share quarter 1,1,1,1,1,1,5"
    assert 'Is "next quarter" the next report' in say("SAP next quarter", page=SHARES).reply


def test_the_reply_says_what_was_understood_about_a_share() -> None:
    reply = say("SAP in a month with 9 judges").reply
    assert "I understood: will the share of SAP (SAP, DE) go up in a month?" in reply
    assert "9 judges instead of 5" in reply
    assert "report" not in reply
    assert "The agents stay" not in say("SAP", "in a month").changed
    assert "Now I need a company" in say("in a month").reply
    assert "cannot start a run" in say("start SAP in a month").changed


def test_a_company_without_prices_gets_a_plain_answer() -> None:
    said = say("DHL in a month")
    assert said.about == About(SubjectKind.PRICE, 3, Horizon.MONTH)
    assert "no current closing price of DHL is known" in said.changed
    assert "closing price" not in say("SAP in a month").changed


def test_a_company_that_is_called_price_is_no_question_about_a_share() -> None:
    listed = [CompanyEntry(1, "T. Rowe Price", "TROW", "US")]
    assert say("research T. Rowe Price", companies=listed).event is not None


def test_team_is_understood_as_well() -> None:
    assert say("make a team for SAP").event is not None


def test_both_ways_out_of_a_refusal_work() -> None:
    for refused, first, second in (
        ("add a bull, 7 judges", "1,1,1,1,1,1,7", "1,1,1,1,1,1,12"),
        ("remove the bear 2 judges", "1,1,1,1,1,1,2", "1,1,1,1,1,1,3"),
        ("exclude the bull and 2 judges", "1,1,1,1,1,1,2", "1,1,1,1,1,1,3"),
        ("skip news, 1 bull on fake:b", "1,1,1,1,1,1,5", "1,1,1,1,0,1,5"),
        ("and a bear", "1,1,1,1,1,1,5", "1,1,1,1,1,2,5"),
        ("only 3 judges", "1,1,1,1,1,1,3", "0,0,0,0,0,0,3"),
        ("without a bull, a bear", "1,1,1,1,1,1,5", "1,1,1,1,1,0,5"),
        ("remove all judges", "1,1,1,1,1,1,1", "1,1,1,1,1,1,1"),
    ):
        reply = say("SAP", refused).reply
        assert UNCHANGED in reply
        ways = reply[reply.index("rite ") :].split('"')[1:4:2]
        assert [counts(say("SAP", way)) for way in ways] == [first, second]


def test_a_draft_says_that_nothing_starts() -> None:
    for message in ("run SAP", "run a forecast for SAP", "start SAP"):
        assert "I only draft and cannot start a run." in say(message).reply
    assert "Nothing starts until you confirm the draft." in say("do SAP").reply


def test_fake_agents_are_counted_in_plain_words() -> None:
    one, two = "openrouter:a/b for the judges, fake:a for the rest", "1 bull, 5 judges, nobody else"
    assert " It is fake: free" in say("a single agent").reply
    assert " All of them are fake: free" in say("SAP").reply
    assert " 1 of them is fake: free" in say(two, one).reply
    assert " 6 of them are fake: free" in say(one).reply


@pytest.mark.parametrize("message", ["hello", "help", "Thanks!"])
def test_small_talk_gets_the_examples(message: str) -> None:
    assert "You can write" in say(message).reply


def test_a_new_line_starts_something_new() -> None:
    for message in (
        "Research SAP\n3 judges\nno news\nbull and bear on fake:x",
        "Research SAP\n- 3 judges\n- no news\n- bull and bear on fake:x",
    ):
        assert summary(say(message)) == "SAP 1,0,1,1,1,1,3 bull=fake:x bear=fake:x"


def test_the_examples_are_understood() -> None:
    examples = say("hello").reply.split('"')[1::2]
    assert len(examples) == 7
    for example in examples:
        assert UNCHANGED not in say("SAP", example).reply
        assert UNCHANGED not in say(example, page=SHARES).reply


def test_judges_take_their_models_in_turn() -> None:
    five = ["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"]
    assert models(say("7 judges").lineup, Role.JUDGE) == [*five, "fake:one", "fake:two"]
    lineup = say("3 judges on fake:a, fake:b").lineup
    assert models(lineup, Role.JUDGE) == ["fake:a", "fake:b", "fake:a"]
    # Those that join go on with the models of the others.
    more = say("add 2 judges", lineup=lineup).lineup
    assert models(more, Role.JUDGE) == ["fake:a", "fake:b", "fake:a", "fake:a", "fake:b"]


def test_the_name_follows_the_agents_unless_it_was_given() -> None:
    lineup = say("no news").lineup
    assert lineup.name == (
        "1 filings analyst, 1 numbers analyst, 1 changes analyst, 1 bull, 1 bear, 5 judges"
    )
    assert say("SAP").lineup.name == "4 analysts, 1 bull, 1 bear, 5 judges"
    # A team from before there was one that compares reports.
    older = say("no changes analyst").lineup
    assert older.name == "3 analysts, 1 bull, 1 bear, 5 judges"
    assert say("7 judges", lineup=older).lineup.name == "3 analysts, 1 bull, 1 bear, 7 judges"
    # Agents that were removed by hand, so that the name is no longer true.
    by_hand = lineup.model_copy(update={"agents": lineup.agents[-2:]})
    assert say("", lineup=by_hand).lineup.name == "2 judges"
    assert say("3 judges", lineup=by_hand).lineup.name == "3 judges"
    own = lineup.model_copy(update={"name": "My favourite"})
    assert say("1 judge", lineup=own).lineup.name == "My favourite"


def test_a_lineup_that_does_not_change_keeps_its_order() -> None:
    lineup = LineupIn(name="Mine", agents=list(reversed(DEFAULTS.lineup().agents)))
    for message in ("what does it cost?", "5 judges"):
        assert say(message, lineup=lineup).lineup == lineup


def test_costs_are_never_rounded_below_the_most_they_can_be() -> None:
    assert dollars(Decimal("1.231"), at_most=True) == "$1.24"
    assert dollars(Decimal("1.231")) == "$1.23"


@pytest.mark.parametrize(
    "piece",
    [
        "the ",
        "a ",
        "1,000,",
        "bull,",
        "1 bull ",
        "no bull and ",
        "fake:a,",
        "-",
        "&",
        "\ufdfa",
        "G ",
    ],
)
def test_no_message_takes_long(piece: str) -> None:
    many = [CompanyEntry(n, f"G Holding {n} Works SE", f"G{n}", "US") for n in range(3000)]
    started = time.monotonic()
    answer = say((piece * 2000)[:2000], companies=many)
    assert time.monotonic() - started < 2  # In fact less than a tenth of that.
    assert len(answer.lineup.agents) <= MOST_AGENTS
    assert len(answer.reply) < 2500
