"""What a run of a lineup would cost, before anything is spent.

It follows the pipeline: analysts read the documents, one more agent compares two reports, bull
and bear read the claims of all these, and judges read those of everybody. Without analysts, or
if they find nothing, the documents take the place of their claims. The prompts are the real
ones, built with empty documents, to which the sizes are added as numbers. So a large estimate
takes neither time nor memory. The tests compare it with real runs.
"""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal

from stockme.chat.phrases import apart, count, dollars
from stockme.forecasting.budget import usd
from stockme.forecasting.changes import build_changes_prompt
from stockme.forecasting.instructions import Instruction
from stockme.forecasting.pipeline import (
    ANALYSTS,
    DEBATERS,
    FIRST_STAGE,
    reads_earlier_report,
)
from stockme.forecasting.plan import (
    Case,
    Change,
    Claim,
    Document,
    Passage,
    PriceCase,
    price_case,
)
from stockme.forecasting.prompts import MAX_OUTPUT_TOKENS, build_prompt, gather_material
from stockme.models import (
    HOME_INDEX,
    ChangeKind,
    Country,
    Direction,
    EarningsEvent,
    PriceQuestion,
    ReportMark,
    Role,
)
from stockme.providers import Prices, ProviderError
from stockme.sources.documents import SHARES, Choice, Stored
from stockme.sources.own_reports import BY_HAND
from stockme.sources.price_history import PastPrices

AskPrices = Callable[[str], Awaitable[Prices]]
STAGES = (FIRST_STAGE, DEBATERS, (Role.JUDGE,))
TIME_LIMIT = 10.0  # Somebody is waiting for the reply.

# How a run usually goes. Rough, until there are real runs to learn from.
BYTES_PER_TOKEN = 4
PAGE_BYTES = 3000
USUAL_OUTPUT_TOKENS = 1500
USUAL_CLAIMS = 8
USUAL_CLAIM_BYTES = 200
USUAL_CHANGES = 5
USUAL_CHANGE_BYTES = 600  # A sentence and two passages.
USUAL_TITLE_BYTES = USUAL_ADDRESS_BYTES = 100

# How far it can go. An answer has room for one long claim or for many tiny ones, and
# each claim is passed on together with the title of its document.
LONGEST_TOKEN_BYTES = 32
TOKENS_AROUND_A_CLAIM = 8  # {"text":"...","document":"D1"}
LONGEST_TITLE_BYTES = 4 * 300
LONGEST_ADDRESS_BYTES = 3 * 2083  # Written as %C3 and the like, one byte becomes three.


@dataclass(frozen=True)
class DocumentSize:
    text_bytes: int
    title_bytes: int | None = None  # None: not known, so the longest one counts.
    address_bytes: int | None = None
    report: ReportMark | None = None  # Of two reports to compare.

    @classmethod
    def of(
        cls, text: str, title: str, address: str, report: ReportMark | None = None
    ) -> "DocumentSize":
        return cls(len(text.encode()), len(title.encode()), len(address.encode()), report)


@dataclass(frozen=True)
class Papers:
    """What the agents of the run would read."""

    sizes: Sequence[DocumentSize]
    source: str  # As the assumptions put it.
    source_with_earlier: str | None = None  # If a team that reads the earlier report gets more.
    warning: str | None = None  # Why a run could not start without documents of its own.
    stored: Choice | None = None  # If the sizes are not those of the request.
    nothing_to_compare: str | None = None  # Why no two of them are marked as reports.
    is_guess: bool = False  # Nobody knows them yet.

    def source_for(self, roles: Collection[Role]) -> str:
        reads_all = reads_earlier_report(roles)
        return self.source_with_earlier if self.source_with_earlier and reads_all else self.source

    def of_team(self, roles: Collection[Role]) -> Sequence[DocumentSize]:
        """Without the earlier report if nobody in this team reads it. Whoever reads everything
        gets no more than a run takes in all, and a guess is that much already without it."""
        if Role.CHANGES in roles or (reads_earlier_report(roles) and not self.is_guess):
            return self.sizes
        return [size for size in self.sizes if size.report is not ReportMark.EARLIER]


def _amount(sizes: Sequence[DocumentSize]) -> str:
    total = sum(size.text_bytes for size in sizes)
    return f"{count(len(sizes), 'document')} with {_pages(total)} of text"


def _pages(size: int) -> str:
    """People know how long a page is, not how long a token is."""
    pages = round(size / PAGE_BYTES)
    return f"about {count(pages, 'page')}" if pages else "less than a page"


# As much as a run takes of stored documents, so that it cannot be more later.
_ASSUMED_SIZES = (DocumentSize(sum(SHARES.values()) // 5),) * 5
_ASSUMED = (
    f"It is not known yet what the agents will read. Assumed are {_amount(_ASSUMED_SIZES)}, the "
    "most that a run takes of stored ones"
)
# And two of them could be reports to compare.
_ASSUMED_WITH_REPORTS = (
    replace(_ASSUMED_SIZES[0], report=ReportMark.NEWEST),
    *_ASSUMED_SIZES[1:],
    replace(_ASSUMED_SIZES[0], report=ReportMark.EARLIER),
)
ASSUMED = Papers(
    _ASSUMED_WITH_REPORTS,
    f"{_ASSUMED}. A short table of past share prices can come on top.",
    is_guess=True,
)


def named_papers(
    sizes: Sequence[DocumentSize],
    history: PastPrices | None = None,
    *,
    nothing_to_compare: str | None = BY_HAND,
) -> Papers:
    amount = _amount(sizes)
    sizes, more = _with_history(sizes, history)
    return Papers(sizes, f"The agents get {amount}{more}.", nothing_to_compare=nothing_to_compare)


def _with_history(
    sizes: Sequence[DocumentSize], history: PastPrices | None
) -> tuple[Sequence[DocumentSize], str]:
    """Every run gets it if there is one, whatever else its agents read."""
    if history is None:
        return sizes, ""
    table = DocumentSize.of(history.text, history.title, history.url)
    return [*sizes, table], ", and the past share prices of the company"


_STORED = "No documents are named, so the agents get what is stored of this company now: "
_PRICES_ALONE = "so the agents get the past share prices of the company alone."
NOTHING_ELSE = f"No news and no filing is stored, {_PRICES_ALONE}"
ALL_TOO_LONG = f"The stored news and filings are too long for a run, {_PRICES_ALONE}"


def stored_papers(choice: Choice) -> Papers:
    """Those that a run would take if it started now."""
    if choice.refusal:
        sizes, more = _with_history(ASSUMED.sizes, choice.history)
        source = f"{_ASSUMED}{more}." if more else ASSUMED.source
        return Papers(sizes, source, warning=f"{choice.refusal}.", stored=choice, is_guess=True)
    if choice.prices_alone:
        sizes, _ = _with_history([], choice.history)
        return Papers(
            sizes,
            ALL_TOO_LONG if choice.left_out else NOTHING_ELSE,
            stored=choice,
            nothing_to_compare=choice.nothing_to_compare,
        )
    stored = [
        _size_of(document, ReportMark.NEWEST if document.id in choice.newest else None)
        for document in choice.taken
    ]
    sizes, more = _with_history(stored, choice.history)
    earlier = [_size_of(document, ReportMark.EARLIER) for document in choice.earlier]
    return Papers(
        [*sizes, *earlier],
        f"{_STORED}{_amount(stored)}{more}.",
        f"{_STORED}{_amount([*stored, *earlier])}{more}.",
        stored=choice,
        nothing_to_compare=choice.nothing_to_compare,
    )


def _size_of(document: Stored, report: ReportMark | None) -> DocumentSize:
    return DocumentSize(document.text_bytes, document.title_bytes, document.url_bytes, report)


@dataclass(frozen=True)
class Estimate:
    budget_usd: Decimal
    usual_usd: Decimal | None = None
    at_most_usd: Decimal | None = None
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Why a run with these models would fail for certain.
    refused: str | None = None
    too_dear: str | None = None  # Why it would probably be stopped without a forecast.


async def estimate(
    agents: Counter[tuple[Role, str]],
    subject: EarningsEvent | PriceQuestion | None,
    papers: Papers,
    ask_prices: AskPrices,
    budget_usd: Decimal,
    *,
    own_budget: bool = False,  # The request itself set a lower one than RUN_BUDGET_USD.
    instructions: Sequence[Instruction] = (),
) -> Estimate:
    missing = [papers.warning] if papers.warning else []
    try:
        prices = await _read_prices({model for _, model in agents}, ask_prices)
    except ProviderError as error:
        return Estimate(
            budget_usd,
            warnings=[f"The cost is not known: {error}.", *missing],
            refused=None if error.retry else str(error),
        )

    numbers = Counter[Role]()
    for (role, _), number in agents.items():
        numbers[role] += number
    case = _case(subject)
    sizes, source = papers.of_team(numbers), papers.source_for(numbers)
    compares = any(size.report for size in sizes)
    if not compares:  # Then nobody asks this agent.
        numbers[Role.CHANGES] = 0
    usual = _prompt_sizes(numbers, case, sizes, instructions, worst=False)
    worst = _prompt_sizes(numbers, case, sizes, instructions, worst=True)

    usual_usd = at_most_usd = Decimal(0)
    spent = dict.fromkeys(STAGES, Decimal(0))  # By each stage,
    held = dict.fromkeys(STAGES, Decimal(0))  # and the most set aside beyond the cost of a call.
    for (role, model), number in agents.items():
        if not numbers[role]:
            continue
        price = prices[model]
        tokens = usual[role] // BYTES_PER_TOKEN
        cost = price.usual.cost(tokens, usual_output(price))
        usual_usd += number * cost
        stage = next(stage for stage in STAGES if role in stage)
        spent[stage] += number * cost
        at_most_usd += number * usd(price.ceiling(worst[role], MAX_OUTPUT_TOKENS))
        # The run has to be able to set aside this much for a call, whatever it then costs.
        hold = price.ceiling(usual[role], MAX_OUTPUT_TOKENS) - cost
        held[stage] = max(held[stage], hold)
    # What has to be free when the dearest call of a stage comes last.
    needed = max(sum(list(spent.values())[: n + 1]) + held[s] for n, s in enumerate(STAGES))
    return Estimate(
        budget_usd,
        usd(usual_usd),
        at_most_usd,
        _assumptions(source, prices, _comparing(agents, papers, compares=compares)),
        _compare(needed, at_most_usd, budget_usd) + missing if usual_usd <= budget_usd else missing,
        too_dear=(
            _too_dear(usual_usd, budget_usd, judges=numbers[Role.JUDGE], own_budget=own_budget)
            if usual_usd > budget_usd
            else None
        ),
    )


def usual_output(price: Prices) -> int:
    return price.output_limit(price.thinking_output_tokens or USUAL_OUTPUT_TOKENS)


async def _read_prices(models: set[str], ask_prices: AskPrices) -> dict[str, Prices]:
    async def read(model: str) -> Prices | ProviderError:
        try:
            return await ask_prices(model)
        except ProviderError as error:
            return error

    names = sorted(models)
    try:
        async with asyncio.timeout(TIME_LIMIT):
            answers = await asyncio.gather(*(read(model) for model in names))
    except TimeoutError:
        raise ProviderError(
            "the price list did not come in time", cost_usd=Decimal(0), retry=True
        ) from None
    # A model that can never be used matters more than a price list that is away.
    for error in sorted(
        (answer for answer in answers if isinstance(answer, ProviderError)), key=lambda e: e.retry
    ):
        raise error
    return {
        name: answer
        for name, answer in zip(names, answers, strict=True)
        if isinstance(answer, Prices)
    }


def _prompt_sizes(
    numbers: Counter[Role],
    case: Case | PriceCase,
    sizes: Sequence[DocumentSize],
    instructions: Sequence[Instruction],
    *,
    worst: bool,
) -> dict[Role, int]:
    """The bytes that an agent of each role reads."""
    longest_title = LONGEST_TITLE_BYTES if worst else USUAL_TITLE_BYTES
    longest_address = LONGEST_ADDRESS_BYTES if worst else USUAL_ADDRESS_BYTES
    titles = [longest_title if s.title_bytes is None else s.title_bytes for s in sizes]
    addresses = [longest_address if s.address_bytes is None else s.address_bytes for s in sizes]
    papers = [
        Document(f"D{number}", "x" * title, "x" * address, case.started_at, "", size.report)
        for number, (title, address, size) in enumerate(
            zip(titles, addresses, sizes, strict=True), start=1
        )
    ]
    nothing = gather_material(case, papers, (), full_text=False)

    def amount(wanted: Callable[[ReportMark | None], bool]) -> int:
        some = [paper for paper in papers if wanted(paper.report)]
        in_full = gather_material(case, some, (), full_text=True)
        texts = sum(size.text_bytes for size in sizes if wanted(size.report))
        return _bytes(in_full.text) - _bytes(nothing.text) + texts if some else 0

    documents = amount(lambda report: True)
    recent = amount(lambda report: report is not ReportMark.EARLIER)
    compared = amount(lambda report: report is not None)

    # What is added to a material by one more claim, without the text of the claim.
    source = replace(papers[-1], title="x" * max(titles))
    passage = Passage("", source.name)
    change = Change(ChangeKind.PROMISE, Direction.UNCLEAR, passage, passage)

    def frame(claim: Claim) -> int:
        one, two = (gather_material(case, [source], [claim] * n, full_text=False) for n in (1, 2))
        return _bytes(two.text) - _bytes(one.text)

    def written(claim: Claim, usual_number: int, usual_bytes: int) -> int:
        if not worst:
            return usual_number * (frame(claim) + usual_bytes)
        one_long = frame(claim) + MAX_OUTPUT_TOKENS * LONGEST_TOKEN_BYTES
        most = MAX_OUTPUT_TOKENS // TOKENS_AROUND_A_CLAIM
        return max(one_long, most * (frame(claim) + LONGEST_TOKEN_BYTES))

    claims = written(Claim("", source.name, Role.NUMBERS), USUAL_CLAIMS, USUAL_CLAIM_BYTES)
    changes = numbers[Role.CHANGES] * written(
        Claim("", source.name, Role.CHANGES, change), USUAL_CHANGES, USUAL_CHANGE_BYTES
    )

    facts = claims * sum(numbers[role] for role in ANALYSTS)
    # Analysts that find nothing leave the documents to the others.
    condensed = changes + (max(facts, documents) if worst or not facts else facts)
    debate = claims * sum(numbers[role] for role in DEBATERS)
    reads = {
        **dict.fromkeys(ANALYSTS, recent),
        Role.CHANGES: compared,
        **dict.fromkeys(DEBATERS, condensed),
        Role.JUDGE: condensed + debate,
    }
    return {
        role: reads[role]
        + (
            build_changes_prompt(papers, nothing, instructions)
            if role is Role.CHANGES
            else build_prompt(role, nothing, instructions)
        ).size
        for role in Role
    }


def _case(event: EarningsEvent | PriceQuestion | None) -> Case | PriceCase:
    now = datetime.now(UTC)
    if isinstance(event, PriceQuestion):
        return price_case(event, now)
    if event is None:  # Any company will do: its name makes no difference to the cost.
        return Case(
            company="Example AG",
            ticker="EXA",
            country=Country.DE,
            index=HOME_INDEX[Country.DE],
            period="2027-Q1",
            eps_estimate=Decimal("1.0000"),
            eps_basis="adjusted",
            currency="EUR",
            report_at=now,
            started_at=now,
        )
    return Case(
        company=event.company.name,
        ticker=event.company.ticker,
        country=event.company.country,
        index=event.company.home_index,
        period=event.period,
        eps_estimate=event.eps_estimate,
        eps_basis=event.eps_basis,
        currency=event.currency,
        report_at=event.report_at,
        started_at=now,
    )


def _bytes(text: str) -> int:
    return len(text.encode())


def _comparing(
    agents: Collection[tuple[Role, str]], papers: Papers, *, compares: bool
) -> list[str]:
    """What the agent that compares two reports adds, if there is one in the team."""
    if all(role is not Role.CHANGES for role, _ in agents):
        return []
    if compares:
        earlier = [size for size in papers.sizes if size.report is ReportMark.EARLIER]
        pages = _pages(sum(size.text_bytes for size in earlier))
        return [f"The newest report is compared with the one before it, {pages} long."]
    return [
        f"{papers.nothing_to_compare}. The agent that compares reports is not asked then and "
        "costs nothing."
    ]


def _assumptions(source: str, prices: Mapping[str, Prices], comparing: Sequence[str]) -> list[str]:
    said = [source, *comparing]
    if any(price.thinking_output_tokens is None for price in prices.values()):
        said.append(f"An agent usually writes {_pages(USUAL_OUTPUT_TOKENS * BYTES_PER_TOKEN)}.")
    for tokens in sorted({p.thinking_output_tokens or 0 for p in prices.values()} - {0}):
        said.append(
            f"An agent on a model that thinks usually writes {_pages(tokens * BYTES_PER_TOKEN)}. "
            "Its thinking counts, because it is paid like the answer. This is a cautious guess "
            "that nobody has measured yet."
        )
    return [
        *said,
        "For the most that it can cost, every agent writes as much as it may, and all prices are "
        "the highest listed ones.",
        "Calls that fail and are repeated cost extra.",
    ]


def _too_dear(usual: Decimal, budget: Decimal, *, judges: int, own_budget: bool) -> str:
    cost, limit = apart(usual, budget)
    who = "this request lets it" if own_budget else "one run may"
    helps = [
        *(["fewer judges"] if judges > 1 else []),
        "cheaper models",
        "fewer documents",
        f"or a higher limit {'in the request' if own_budget else 'per run in the settings'}",
    ]
    return (
        f"This run usually costs about {cost}, but {who} spend {limit} at most. So it would "
        "probably be stopped with the money spent and without a forecast. What helps: "
        f"{', '.join(helps)}"
    )


def _compare(needed: Decimal, at_most: Decimal, budget: Decimal) -> list[str]:
    if needed > budget:
        return [
            "A run sets aside the highest possible price of each call before it makes it. For "
            f"this team, the budget of {dollars(budget)} could be too small for that, and then "
            "the run would be stopped without a forecast."
        ]
    if at_most > budget:
        return [
            f"The budget of {dollars(budget)} should be enough, but if the agents write far more "
            "than usual, the run would be stopped without a forecast."
        ]
    return []
