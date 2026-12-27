"""Answers one message: reads it, drafts, prices the draft and says all that in plain words."""

import re
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

from stockme.api.schemas import LineupAgentIn, LineupIn
from stockme.chat.catalogue import Catalogue, CompanyEntry
from stockme.chat.companies import Found, Mention, find_companies, similar
from stockme.chat.estimate import (
    ASSUMED,
    AskPrices,
    DocumentSize,
    Estimate,
    Papers,
    estimate,
    named_papers,
    stored_papers,
)
from stockme.chat.lineup import MODEL_EXAMPLES, Defaults, describe, differences, edit, rename
from stockme.chat.models import PLAIN_NAME, in_full
from stockme.chat.phrases import about, count, dollars, listed, quote, some, written_day
from stockme.chat.saved import describe_instructions, draft_of, take_team
from stockme.chat.topic import SPAN_NAMES, About, read_topic
from stockme.chat.understand import Refused, UnknownWords, Wishes, understand
from stockme.chat.words import Token, tokenize
from stockme.forecasting.instructions import SavedTeam
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.forecasting.repeats import Counting
from stockme.models import EarningsEvent, SubjectKind
from stockme.providers import Fake, split_model
from stockme.sources.own_reports import BY_HAND, NOT_READ_BY_THEM

# Why a run of these models on this event could not start now: the report is already out, or
# the monthly budget does not allow it.
ForeseeRefusal = Callable[[EarningsEvent, Collection[str]], Awaitable[Obstacle | None]]
# Whether a run of these agents would be scored, with the number of the saved team that they are, if
# that is known, and its usual cost.
ForeseeCounting = Callable[
    [EarningsEvent, Sequence[LineupAgentIn], int | None, Decimal | None],
    Awaitable[Counting | None],
]

ASKS_ABOUT = {"research", "forecast", "predict", "about"}
EXAMPLES = (
    'You can write "SAP in a month with 9 judges", "SAP earnings", "without news", '
    '"a single agent", "add 2 judges", '
    '"set the judges to 7" or "2 judges on fake:one and 3 judges on fake:two".'
)


# Such as "anthropic/claude-sonnet-4.5".
BARE_MODEL = re.compile(r"(?<![\w:/.])[A-Za-z][\w.-]*/[\w.]*[-\d]")


@dataclass(frozen=True)
class Answer:
    reply: str
    changed: str  # The part of the reply that is about this message.
    lineup: LineupIn
    event: EarningsEvent | None
    papers: Papers
    estimate: Estimate
    obstacle: Obstacle | None  # Why this draft cannot be started.
    counting: Counting | None  # Whether its forecast would be scored.
    about: About  # The kind of question, the company and for a share how far ahead.
    chosen: bool = False  # Whether the message itself said something of that.
    # The saved team that `lineup` is, if it was named by its number and not changed since.
    team: SavedTeam | None = None


ABOUT_A_REPORT = About()


@dataclass(frozen=True)
class _Understood:
    """One message."""

    about: About
    wishes: Wishes = field(default_factory=Wishes)
    event: EarningsEvent | None = None  # The report that it names, or None.
    guess: list[str] = field(default_factory=list)
    names_topic: bool = False  # And not only the agents.


class Desk:
    """All that the chat can reach: a read-only catalogue, prices, why a run would be refused
    and whether it would count. Not the runner, not the providers, no way to write."""

    def __init__(
        self,
        catalogue: Catalogue,
        ask_prices: AskPrices,
        foresee_refusal: ForeseeRefusal,
        foresee_counting: ForeseeCounting,
        usable: Collection[str],
        defaults: Defaults,
        budget_usd: Decimal,
    ) -> None:
        self.catalogue = catalogue
        self.ask_prices = ask_prices
        self.foresee_refusal = foresee_refusal
        self.foresee_counting = foresee_counting
        self.usable = usable
        self.defaults = defaults
        self.budget_usd = budget_usd

    async def answer(
        self,
        message: str,
        lineup: LineupIn | None,
        event_id: int | None,
        documents: Sequence[DocumentSize],
        page: About = ABOUT_A_REPORT,
        *,
        of_a_run: bool = False,
        team: SavedTeam | None = None,
    ) -> Answer:
        """`page` is what is chosen now. The number of a report says more than it. `of_a_run` says
        that the documents are all that another run has read. `team` is the saved one that `lineup`
        is."""
        event, ahead, said = await self._read_current(event_id)
        if event:
            page = replace(page, kind=SubjectKind.EARNINGS, company_id=event.company_id)
        current = rename(lineup) if lineup else self.defaults.lineup()
        after, wishes = current, Wishes()
        refusal: Refused | None = None
        about, chosen = page, False
        try:
            message, number = take_team(message)
            message = await self._with_models_in_full(message, current)
            tokens = tokenize(message)
            understood = await self._read(message, tokens, page)
            wishes, named = understood.wishes, understood.event
            if number is None:
                after = edit(lineup and current, wishes, self.defaults)
            else:
                picked = await self.catalogue.team(number)
                after, team = draft_of(picked, number, wishes), picked
            said += understood.guess
            about, chosen = understood.about, understood.names_topic
            if about.kind is SubjectKind.PRICE:
                event = None
                if understood.names_topic:
                    said += await self._describe_share(about)
            if named and not (event and event.company_id == named.company_id and ahead):
                if event and event.company_id != named.company_id:
                    said.append(
                        f"This is now about {named.company.name}, not {event.company.name}."
                    )
                event, ahead = named, True
            if number is not None:
                said.append(f"This is team {number} as it was saved.")
            elif named or wishes != Wishes():
                said += _describe_changes(current, after, first=lineup is None)
            elif tokens and not understood.names_topic:
                said.append(EXAMPLES)
            if team and number is None and after.agents != current.agents:
                if team.instructions:
                    said.append(
                        f"It is no longer team {team.id}, so it has no instruction of yours."
                    )
                team = None
        except Refused as reason:
            refusal = reason

        if documents:
            history = None  # One of the documents already, if they are those of another run.
            if event and not of_a_run:
                history = await self.catalogue.price_history(event.company_id)
            why = NOT_READ_BY_THEM if of_a_run else BY_HAND
            papers = named_papers(documents, history, nothing_to_compare=why)
        elif event:
            papers = stored_papers(await self.catalogue.stored_documents(event.company_id))
        else:
            papers = ASSUMED
        price = await estimate(
            Counter((agent.role, agent.model) for agent in after.agents),
            event,
            papers,
            self.ask_prices,
            self.budget_usd,
            instructions=team.instructions if team else (),
        )
        obstacle = None
        if about.kind is SubjectKind.EARNINGS:
            obstacle = await self._obstacle(event, ahead, after, price)
        counting = None
        if event and ahead:
            counting = await self.foresee_counting(
                event, after.agents, team.id if team else None, price.usual_usd
            )
        if refusal:
            # What is in the way, and not once more what the draft still is.
            if isinstance(refusal, UnknownWords):
                why = (
                    'I did not get that, so nothing has changed: try something like "use 7 '
                    f'judges".{refusal}'
                )
            else:
                why = f"{refusal} So nothing has changed."
            reply = " ".join([why, *said])
            return Answer(
                *(reply, reply, after, event, papers, price, obstacle, counting, about), team=team
            )
        state: list[str] = []  # What the draft is now, whatever the message was.
        if event:
            subject = f"This draft is about {_describe_report(event)}."
            (state if event.id == event_id else said).append(subject)
            about = replace(about, company_id=event.company_id)
        state.append(_describe_agents(after))
        if team and team.instructions:
            state.append(f"It gets {describe_instructions(team.instructions)}.")
        if about.kind is SubjectKind.EARNINGS:  # A share has an estimate of its own.
            state += _describe_cost(price)
        if counting and not obstacle:  # What cannot start will not be scored either.
            state.append(counting.text)
        end = ["I only draft and cannot start a run."] if wishes.wants_start else []
        if obstacle:
            state.append(obstacle.text)
        elif end:
            end.append("Confirm the draft to start it.")
        else:
            state.append("Nothing starts until you confirm the draft.")
        reply, changed = " ".join([*said, *state, *end]), " ".join([*said, *end])
        return Answer(
            *(reply, changed, after, event, papers, price, obstacle, counting, about, chosen),
            team=team,
        )

    async def _with_models_in_full(self, message: str, current: LineupIn) -> str:
        if PLAIN_NAME.search(message) is None:
            return message
        drafted = {agent.model for agent in [*current.agents, *self.defaults.lineup().agents]}
        known = drafted | set(await self.catalogue.models())
        return in_full(message, known, [one.name for one in await self.catalogue.companies()])

    async def _read_current(
        self, event_id: int | None
    ) -> tuple[EarningsEvent | None, bool, list[str]]:
        if event_id is None:
            return None, False, []
        report = await self.catalogue.report(event_id)
        if report is None:
            return None, False, ["The report of this draft no longer exists."]
        return report.event, report.ahead, []

    async def _describe_share(self, about: About) -> list[str]:
        ahead = SPAN_NAMES[about.horizon]
        company = await self._company(about.company_id)
        if company is None:
            return [
                f"I understood: will a share go up {ahead}? Now I need a company, such as in "
                f'"SAP {ahead}".'
            ]
        said = [f"I understood: will the share of {company} go up {ahead}?"]
        if not await self.catalogue.has_current_close(company.id):
            said.append(
                f"This cannot be asked yet, because no current closing price of {company.name} is "
                "known."
            )
        return said

    async def _company(self, company_id: int | None) -> CompanyEntry | None:
        companies = await self.catalogue.companies()
        return next((company for company in companies if company.id == company_id), None)

    async def _read(self, message: str, tokens: list[Token], page: About) -> _Understood:
        """What the message asks for, and what it is about. Raises Refused."""
        if not tokens:
            return _Understood(page)
        companies = await self.catalogue.companies()
        found = find_companies(tokens, companies)
        company = _choose(tokens, found.mentions)
        topic = read_topic(tokens, found.mentions, found.countries, page.kind)
        try:
            wishes = understand(topic.tokens, topic.mentions, topic.countries)
        except UnknownWords:
            hint = _hint(message, tokens, found, companies)
            # "Siemens earnings" is about a company, while "asdf" can be anything.
            wants = topic.kind or any(token.word in ASKS_ABOUT for token in tokens)
            if not (hint or found.mentions) and (wants or not page.company_id):
                hint = " If you mean a company, I do not know it. It has to be added first."
            raise UnknownWords(hint) from None
        guess = []
        if company and found.mentions[0].guessed:
            guess.append(f"I took {_written(tokens, found.mentions[0])} for {company}.")
        names_topic = company is not None or topic.kind is not None
        about = About(
            topic.kind or page.kind,
            company.id if company else page.company_id,
            topic.horizon or page.horizon,
        )
        if about.kind is SubjectKind.PRICE:
            return _Understood(about, wishes, None, guess, names_topic)
        # "Earnings" alone is about the company of the page, if there is one.
        if company is None and page.kind is SubjectKind.PRICE:
            company = next((one for one in companies if one.id == page.company_id), None)
        if company is None:
            return _Understood(about, wishes, None, guess, names_topic)
        event = await self.catalogue.next_report(company.id)
        if event is None:
            raise Refused(f"{company} has no report ahead that I know of. Add its next one first.")
        return _Understood(about, wishes, event, guess, names_topic)

    async def _obstacle(
        self, event: EarningsEvent | None, ahead: bool, lineup: LineupIn, price: Estimate
    ) -> Obstacle | None:
        if event is None:
            return Obstacle(
                BlockedBy.NO_COMPANY,
                "This cannot start yet, because it needs a company with a report ahead.",
            )
        if not ahead:
            return Obstacle(
                BlockedBy.REPORT_TIME_PASSED,
                "This cannot start, because the report time has passed.",
            )
        needed = {split_model(agent.model)[0] for agent in lineup.agents}
        if missing := sorted(needed - set(self.usable)):
            return Obstacle(
                BlockedBy.NO_KEY,
                f"This cannot start, because no API key is set for {listed(missing)}.",
            )
        if refusal := await self.foresee_refusal(event, {a.model for a in lineup.agents}):
            return replace(refusal, text=f"This cannot start. {refusal.text}.")
        # Last, because another model would not help against the others.
        if price.refused:
            return Obstacle(BlockedBy.NO_PRICE, f"This cannot start: {price.refused}.")
        if price.too_dear:
            return Obstacle(BlockedBy.OVER_RUN_BUDGET, f"This cannot start. {price.too_dear}.")
        return None


def _describe_report(event: EarningsEvent) -> str:
    company = event.company
    return (
        f"{company.name} ({company.ticker}, {company.country}), whose report for {event.period} "
        f"is expected on {written_day(event.report_at)}"
    )


def _choose(tokens: list[Token], mentions: list[Mention]) -> CompanyEntry | None:
    named: dict[int, CompanyEntry] = {}
    for mention in mentions:
        if len(mention.candidates) > 1:
            written = _written(tokens, mention)
            options = some([str(company) for company in mention.candidates], "or")
            countries = {company.country for company in mention.candidates}
            advice = "Please write the full name or the ticker."
            if len(countries) == len(mention.candidates):
                word = " ".join(token.raw for token in tokens[mention.start : mention.end])
                advice = f"Please write {quote(f'{word} US')} or {quote(f'{word} DE')}."
            raise Refused(f"{written} could be {options}. {advice}")
        named[mention.candidates[0].id] = mention.candidates[0]
    if len(named) > 1:
        names = some([company.name for company in named.values()])
        raise Refused(f"You named {names}. A draft is for one company, so which one?")
    return next(iter(named.values()), None)


def _hint(
    message: str, tokens: list[Token], found: Found, companies: Sequence[CompanyEntry]
) -> str:
    """What the words in the way could be about."""
    if BARE_MODEL.search(message):
        return f" A model is written with its provider in front: {MODEL_EXAMPLES}."
    if found.mentions:
        # "General Electric" is not General Motors, though it begins like it.
        close = found.mentions[0].candidates if found.mentions[0].guessed else []
    else:
        tickers = {company.ticker for company in companies}
        for token in tokens:
            if token.ticker in tickers and len(token.ticker or "") > 1:
                return f" If you mean the ticker {token.ticker}, write ${token.ticker}."
        close = similar((token.word for token in tokens), companies)
    if not close:
        return ""
    return f" Did you mean {some([str(company) for company in close], 'or')}?"


def _written(tokens: list[Token], mention: Mention) -> str:
    return quote(" ".join(token.raw for token in tokens[mention.start : mention.end]))


def _describe_changes(before: LineupIn, after: LineupIn, *, first: bool) -> list[str]:
    changed = differences(before, after)
    if first:
        if not changed:
            return ["This is the usual team."]
        return [f"Different from the usual team: {listed(changed)}."]
    return [f"Changed: {listed(changed)}."] if changed else ["The agents stay as they are."]


def _describe_agents(lineup: LineupIn) -> str:
    said = f"The team has {count(len(lineup.agents), 'agent')}: {describe(lineup.agents)}."
    fakes = sum(split_model(agent.model)[0] == Fake.name for agent in lineup.agents)
    if fakes:
        which = f"{fakes:,} of them {'is' if fakes == 1 else 'are'}"
        if fakes == len(lineup.agents):
            which = "It is" if fakes == 1 else "All of them are"
        said += f" {which} fake: free, but with made-up answers, so only good for a test."
    return said


def _describe_cost(price: Estimate) -> list[str]:
    if price.usual_usd is None or price.at_most_usd is None:
        return price.warnings
    if not price.at_most_usd:
        return ["It costs nothing.", *price.warnings]
    return [
        f"It usually costs {about(price.usual_usd)}, and at most "
        f"{dollars(price.at_most_usd, at_most=True)} if no call has to be repeated.",
        *price.warnings,
    ]
