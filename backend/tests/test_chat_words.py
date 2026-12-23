"""What the chat makes of a message, without a database."""

import time
from collections import Counter

import pytest

from stockme.api.schemas import LineupIn
from stockme.chat.catalogue import CompanyEntry
from stockme.chat.companies import find_companies
from stockme.chat.lineup import MOST_AGENTS, Defaults, Edited, edit
from stockme.chat.understand import understand
from stockme.chat.words import ORDINARY, tokenize
from stockme.config import Settings
from stockme.models import Role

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
            ("Amazon.com, Inc.", "AMZN", "US"),
            ("McDonald's Corporation", "MCD", "US"),
            ("Procter & Gamble Company", "PG", "US"),
            ("Berkshire Hathaway Inc.", "BRK-B", "US"),
        ]
    )
]
DEFAULTS = Defaults(Settings())
ROLES = ("filings", "news", "numbers", "bull", "bear", "judge")


def named(message: str) -> list[list[str]]:
    """The tickers and countries of the candidates, for each place that names a company."""
    found = find_companies(tokenize(message), COMPANIES)
    return [[f"{c.ticker} {c.country}" for c in mention.candidates] for mention in found.mentions]


def ask(message: str, current: LineupIn | None = None) -> tuple[Edited, list[str]]:
    """The new lineup, and the words that nothing was made of."""
    tokens = tokenize(message)
    find_companies(tokens, COMPANIES)
    edited = edit(current, understand(tokens, follow_up=current is not None), DEFAULTS)
    return edited, [token.raw for token in tokens if not token.used]


def counts(lineup: LineupIn) -> tuple[int, ...]:
    agents = Counter(str(agent.role) for agent in lineup.agents)
    return tuple(agents[role] for role in ROLES)


def models(lineup: LineupIn, role: Role) -> list[str]:
    return [agent.model for agent in lineup.agents if agent.role is role]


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


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("", (1, 1, 1, 1, 1, 5)),
        ("Research SAP with 5 judges", (1, 1, 1, 1, 1, 5)),
        ("seven judges, two bears", (1, 1, 1, 1, 2, 7)),
        ("SAP with twenty-five judges", (1, 1, 1, 1, 1, 25)),
        ("a dozen judges and a couple of bulls", (1, 1, 1, 2, 1, 12)),
        ("two hundred judges", (1, 1, 1, 1, 1, 200)),
        ("5 bulls/3 bears", (1, 1, 1, 5, 3, 5)),
        ("without news", (1, 0, 1, 1, 1, 5)),
        ("no bull", (1, 1, 1, 0, 1, 5)),
        ("no bull, 7 judges", (1, 1, 1, 0, 1, 7)),
        ("without news, bull or bear and with 3 judges", (1, 0, 1, 0, 0, 3)),
        ("without a bull and a bear", (1, 1, 1, 0, 0, 5)),
        ("leave the bear out", (1, 1, 1, 1, 0, 5)),
        ("don't use the news analyst", (1, 0, 1, 1, 1, 5)),
        ("no analysts", (0, 0, 0, 1, 1, 5)),
        ("6 analysts", (2, 2, 2, 1, 1, 5)),
        ("3 news analysts", (1, 3, 1, 1, 1, 5)),
        ("single agent", (0, 0, 0, 0, 0, 1)),
        ("SAP with only one agent please", (0, 0, 0, 0, 0, 1)),
        ("a single agent and a bull", (0, 0, 0, 1, 0, 1)),
        ("3 judges and nobody else", (0, 0, 0, 0, 0, 3)),
        ("only judges", (0, 0, 0, 0, 0, 5)),
        ("only 3 judges", (1, 1, 1, 1, 1, 3)),
        ("make it 7 judges", (1, 1, 1, 1, 1, 7)),
        ("No, make it 7 judges", (1, 1, 1, 1, 1, 7)),
        ("set the judges to 9", (1, 1, 1, 1, 1, 9)),
        ("judges: 9", (1, 1, 1, 1, 1, 9)),
        ("add a news analyst", (1, 2, 1, 1, 1, 5)),
        ("plus a judge", (1, 1, 1, 1, 1, 6)),
        ("2 more judges", (1, 1, 1, 1, 1, 7)),
        ("another judge", (1, 1, 1, 1, 1, 6)),
        ("one judge fewer", (1, 1, 1, 1, 1, 4)),
        ("remove a judge", (1, 1, 1, 1, 1, 4)),
        ("remove the bear and two judges", (1, 1, 1, 1, 0, 3)),
        ("raise the judges by 2", (1, 1, 1, 1, 1, 7)),
    ],
)
def test_numbers_of_agents(message: str, expected: tuple[int, ...]) -> None:
    edited, not_understood = ask(message, DEFAULTS.lineup())
    assert counts(edited.lineup) == expected
    assert (not_understood, edited.problems) == ([], [])


def test_a_first_message_can_name_what_is_there_anyway() -> None:
    edited, _ = ask("5 judges plus a bull")
    assert counts(edited.lineup) == (1, 1, 1, 1, 1, 5)


@pytest.mark.parametrize(
    ("message", "problem"),
    [
        ("0 judges", "at least one judge"),
        ("no judges", "at least one judge"),
        ("1000000 judges", "up to 1,000 agents"),
        (f"{'9' * 1900} judges", "up to 1,000 agents"),
        ("million " * 200 + "judges", "up to 1,000 agents"),
        ("600 bulls and 600 bears", "up to 1,000 agents, not 1,208"),
        ("remove 9 judges", "cannot remove 9 of 5 judges"),
        ("two analysts", "three kinds of analysts"),
    ],
)
def test_odd_numbers_change_nothing_and_say_why(message: str, problem: str) -> None:
    edited, _ = ask(message, DEFAULTS.lineup())
    assert counts(edited.lineup) == (1, 1, 1, 1, 1, 5)
    assert problem in " ".join(edited.problems)
    assert len(" ".join(edited.problems)) < 200


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("-3 judges", ["-3"]),
        ("2.5 judges", ["2.5"]),
        ("more judges", ["more", "judges"]),
        ("not 5 judges", ["not", "5", "judges"]),
        ("don't add 5 judges", ["don't", "add", "5", "judges"]),
        ("double the judges", ["double"]),
        ("100 agents", ["100"]),
        ("research Unknown Corp", ["Unknown", "Corp"]),
        ("SAP US", ["US"]),
    ],
)
def test_what_is_not_understood_changes_nothing_and_is_named(
    message: str, words: list[str]
) -> None:
    edited, not_understood = ask(message, DEFAULTS.lineup())
    assert counts(edited.lineup) == (1, 1, 1, 1, 1, 5)
    assert not_understood == words


@pytest.mark.parametrize(
    ("message", "judge", "bull", "news"),
    [
        ("use fake:a for the judges", "a", "steady", "steady"),
        ("judges on fake:a, bull on fake:b", "a", "b", "steady"),
        ("use fake:a for the judges and the bull", "a", "a", "steady"),
        ("fake:a judges", "a", "steady", "steady"),
        ("use fake:a for the judges and fake:b for the rest", "a", "b", "b"),
        ("fake:a for the bull, fake:b for everyone", "b", "a", "b"),
        ("use fake:a.", "a", "a", "a"),
        ("the filings, news and numbers analysts should run on fake:a", "one", "steady", "a"),
    ],
)
def test_models(message: str, judge: str, bull: str, news: str) -> None:
    edited, not_understood = ask(message, DEFAULTS.lineup())
    assert counts(edited.lineup) == (1, 1, 1, 1, 1, 5)
    assert models(edited.lineup, Role.JUDGE)[0] == f"fake:{judge}"
    assert models(edited.lineup, Role.BULL) == [f"fake:{bull}"]
    assert models(edited.lineup, Role.NEWS) == [f"fake:{news}"]
    assert not_understood == []


def test_judges_take_their_models_in_turn() -> None:
    edited, _ = ask("7 judges")
    five = ["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"]
    assert models(edited.lineup, Role.JUDGE) == [*five, "fake:one", "fake:two"]
    edited, _ = ask("use fake:a and fake:b for 3 judges", edited.lineup)
    assert models(edited.lineup, Role.JUDGE) == ["fake:a", "fake:b", "fake:a"]


def test_judges_that_join_use_the_models_of_the_others_or_their_own() -> None:
    lineup = ask("3 judges on fake:a")[0].lineup
    assert models(ask("add a judge", lineup)[0].lineup, Role.JUDGE) == ["fake:a"] * 4
    lineup = ask("add 2 judges on fake:b", lineup)[0].lineup
    assert models(lineup, Role.JUDGE) == ["fake:a"] * 3 + ["fake:b"] * 2


@pytest.mark.parametrize("model", ["gpt:4", "fake:", "https://evil.example/x", "FAKE:a"])
def test_models_that_cannot_be_used(model: str) -> None:
    edited, _ = ask(f"use {model} for the judges", DEFAULTS.lineup())
    assert edited.lineup == DEFAULTS.lineup()
    # "fake:" without a model is just the word "fake".
    assert model == "fake:" or "provider:model" in edited.problems[0]


def test_the_name_follows_the_agents_unless_it_was_given() -> None:
    lineup = ask("no news")[0].lineup
    assert lineup.name == "1 filings analyst, 1 numbers analyst, 1 bull, 1 bear, 5 judges"
    assert ask("1 judge", lineup)[0].lineup.name.endswith("1 bear, 1 judge")
    own = LineupIn(name="My favourite", agents=lineup.agents)
    assert ask("1 judge", own)[0].lineup.name == "My favourite"


def test_a_lineup_that_does_not_change_keeps_its_order() -> None:
    lineup = LineupIn(name="Mine", agents=list(reversed(DEFAULTS.lineup().agents)))
    assert ask("what does it cost?", lineup)[0].lineup == lineup


@pytest.mark.parametrize(
    "piece",
    [
        "the ",
        "a ",
        "1,000,",
        "million ",
        "fake:a and ",
        "not ",
        "leave ",
        "-",
        "&",
        "\ufdfa",
        "SAP ",
    ],
)
def test_no_message_takes_long(piece: str) -> None:
    started = time.monotonic()
    edited, _ = ask((piece * 2000)[:2000])
    assert time.monotonic() - started < 1  # In fact less than a tenth of that.
    assert len(edited.lineup.agents) <= MOST_AGENTS
