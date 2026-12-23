"""Answers one message: reads it, drafts, prices the draft and says all that in plain words."""

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from stockme.api.schemas import LineupIn
from stockme.chat.catalogue import Catalogue
from stockme.chat.companies import Found, find_companies
from stockme.chat.estimate import AskPrices, DocumentSize, Estimate, estimate
from stockme.chat.lineup import Defaults, describe, edit
from stockme.chat.phrases import count, dollars, listed, quote
from stockme.chat.understand import understand
from stockme.chat.words import Token, tokenize, word_set
from stockme.models import EarningsEvent, Role
from stockme.providers import Fake, split_model

EXAMPLES = (
    'You can write "research SAP with 5 judges", "without news", "a single agent", '
    '"make it 7 judges" or "use fake:steady for the judges".'
)
MOST_NAMED = 5  # So many companies or odd words fit into a reply that is still read.
# Without anything else, "go" means start. In "go with 5 judges" it does not.
GO = word_set("go run")
GO_ON = GO | word_set("ahead it now please yes ok okay the this lineup")


@dataclass(frozen=True)
class Answer:
    reply: str
    lineup: LineupIn
    event: EarningsEvent | None
    estimate: Estimate
    obstacle: str | None  # Why this draft cannot be started.


@dataclass
class _Subject:
    """The report that the draft is about, and what there is to say about finding it."""

    event: EarningsEvent | None = None
    ahead: bool = False
    said: list[str] = field(default_factory=list)


class Desk:
    """All that the chat can reach: a read-only catalogue and prices. Not the runner, not
    the providers, no way to write."""

    def __init__(
        self,
        catalogue: Catalogue,
        ask_prices: AskPrices,
        usable: Collection[str],
        defaults: Defaults,
        budget_usd: Decimal,
    ) -> None:
        self.catalogue = catalogue
        self.ask_prices = ask_prices
        self.usable = usable
        self.defaults = defaults
        self.budget_usd = budget_usd

    async def answer(
        self,
        message: str,
        lineup: LineupIn | None,
        event_id: int | None,
        documents: Sequence[DocumentSize],
    ) -> Answer:
        tokens = tokenize(message)
        subject = await self._find_report(tokens, event_id)
        wishes = understand(tokens, follow_up=lineup is not None)
        edited = edit(lineup, wishes, self.defaults)
        lineup = edited.lineup

        price = await estimate(
            Counter((agent.role, agent.model) for agent in lineup.agents),
            subject.event,
            documents,
            self.ask_prices,
            self.budget_usd,
        )
        obstacle = self._obstacle(subject, lineup, price)

        words = {token.word for token in tokens}
        wants_start = wishes.wants_start or bool(words & GO and words <= GO_ON)
        said = [
            *subject.said,
            *edited.done,
            *edited.problems,
            *_not_understood(tokens),
            _describe_agents(lineup),
            *_describe_cost(price),
        ]
        if obstacle:
            said.append(obstacle)
        elif wants_start:
            said.append("I only draft and cannot start a run. Confirm the draft to start it.")
        else:
            said.append("Nothing starts until you confirm the draft.")
        return Answer(" ".join(said), lineup, subject.event, price, obstacle)

    async def _find_report(self, tokens: list[Token], event_id: int | None) -> _Subject:
        companies = await self.catalogue.companies() if tokens else []
        found = find_companies(tokens, companies)
        current = _Subject()
        if event_id is not None:
            report = await self.catalogue.report(event_id)
            if report is None:
                current.said.append("The report of this draft no longer exists.")
            else:
                current = _Subject(report.event, report.ahead)
        if not found.mentions or (found.mentions[0].short and current.event):
            if current.event:
                current.said.append(f"This draft is about {_describe_report(current.event)}.")
            suggested = _suggest(found)
            if not current.event and not suggested:
                suggested = ["I found no company here that I know. It has to be added first."]
            current.said += suggested
            return current

        named = {c.id: c for mention in found.mentions for c in mention.candidates}
        unclear = [mention for mention in found.mentions if len(mention.candidates) > 1]
        if unclear:
            options = [str(company) for company in unclear[0].candidates]
            return _Subject(
                said=[
                    f"{quote(unclear[0].written)} could be {_some(options, 'or')}. Which one do "
                    "you mean? Give the full name, or add US or DE."
                ]
            )
        if len(named) > 1:
            names = _some([company.name for company in named.values()])
            return _Subject(said=[f"You named {names}. A draft is for one company, so which one?"])

        company = next(iter(named.values()))
        said = []
        if found.mentions[0].short:
            said.append(f"I took {quote(found.mentions[0].written)} for {company}.")
        event = await self.catalogue.next_report(company.id)
        if event is None:
            said.append(f"{company} has no report ahead that I know of. Add its next one first.")
        else:
            said.append(f"This draft is about {_describe_report(event)}.")
        return _Subject(event, event is not None, said)

    def _obstacle(self, subject: _Subject, lineup: LineupIn, price: Estimate) -> str | None:
        if subject.event is None:
            return "This cannot start yet, because it needs a company with a report ahead."
        if not subject.ahead:
            return "This cannot start, because the report time has passed."
        needed = {split_model(agent.model)[0] for agent in lineup.agents}
        if missing := sorted(needed - set(self.usable)):
            return f"This cannot start, because no API key is set for {listed(missing)}."
        if price.refused:
            return f"This cannot start: {price.refused}."
        return None


def _describe_report(event: EarningsEvent) -> str:
    company = event.company
    return (
        f"{company.name} ({company.ticker}, {company.country}), whose report for {event.period} "
        f"is expected on {event.report_at:%Y-%m-%d}"
    )


def _suggest(found: Found) -> list[str]:
    if found.ordinary:
        ticker = found.ordinary[0]
        return [f"If you mean the ticker {ticker}, write ${ticker}."]
    if found.similar:
        return [f"Did you mean {_some([str(company) for company in found.similar], 'or')}?"]
    return []


def _not_understood(tokens: Sequence[Token]) -> list[str]:
    parts: list[list[str]] = []
    together = False
    for token in tokens:
        if token.used:
            together = False
            continue
        if together:
            parts[-1].append(token.raw)
        else:
            parts.append([token.raw])
        together = not token.end
    if not parts:
        return []
    return [f"I did not understand {_some([quote(' '.join(p)) for p in parts])}. {EXAMPLES}"]


def _some(parts: Sequence[str], word: str = "and") -> str:
    if len(parts) > MOST_NAMED:
        parts = [*parts[:MOST_NAMED], f"{len(parts) - MOST_NAMED:,} more"]
    return listed(parts, word)


def _describe_agents(lineup: LineupIn) -> str:
    roles = Counter(Role(agent.role) for agent in lineup.agents)
    said = f"The lineup has {count(roles.total(), 'agent')}: {describe(roles)}."
    fakes = sum(split_model(agent.model)[0] == Fake.name for agent in lineup.agents)
    if fakes:
        which = "All of them" if fakes == len(lineup.agents) else f"{fakes:,} of them"
        verb = "is" if fakes == 1 else "are"
        said += f" {which} {verb} fake: free, but with made-up answers, so only good for a test."
    return said


def _describe_cost(price: Estimate) -> list[str]:
    if price.usual_usd is None or price.at_most_usd is None:
        return price.warnings
    if not price.at_most_usd:
        return ["It costs nothing."]
    return [
        f"It usually costs about {dollars(price.usual_usd)}, and at most "
        f"{dollars(price.at_most_usd, at_most=True)} if no call has to be repeated.",
        *price.warnings,
    ]
