"""Works out what a look back costs, starts it and sees it through."""

import asyncio
from dataclasses import dataclass
from decimal import ROUND_UP, Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.chat.estimate import BYTES_PER_TOKEN, TIME_LIMIT, usual_output
from stockme.chat.phrases import exact
from stockme.db import UNIQUE_VIOLATION, error_code, one_moment
from stockme.forecasting.background import Background
from stockme.forecasting.budget import Budget, usd
from stockme.forecasting.calls import ANSWERS, PaidCalls, Tools
from stockme.forecasting.monthly import take_turn
from stockme.forecasting.obstacles import BlockedBy, Obstacle, Shortage
from stockme.forecasting.plan import RunStopped
from stockme.forecasting.prompts import MAX_OUTPUT_TOKENS
from stockme.lab.counting import LeftOut
from stockme.looking_back import switch
from stockme.looking_back.answer import Explanation, read_answer
from stockme.looking_back.candidates import Candidate, find_candidates, newest_results
from stockme.looking_back.material import Material, gather
from stockme.looking_back.prompt import LOOK_BACK_VERSION, build_prompt
from stockme.models import (
    Forecast,
    LookBack,
    LookBackCall,
    LookBackStatus,
    PriceResult,
    Question,
    Result,
)
from stockme.providers import Fake, Prices, Prompt, ProviderError, is_fake, split_model

WHAT = "look back"

# For the switch, which has to name a cost before there is anything to read. Rough, until there are
# real ones to learn from. The longest is the room in material.py and what usually stands around it.
# Titles and addresses can make a prompt longer. One that starts by itself keeps to what the longest
# would cost all the same, so the switch promises no less than what each can cost.
USUAL_PROMPT_BYTES = 90_000
LONGEST_PROMPT_BYTES = 200_000

NOT_SCORED = {
    LeftOut.NOT_FIRST_RUN: "Only the first forecast of a team is scored, and this is a later one",
    LeftOut.LOCKED_LATE: "This forecast locked too late to be scored",
    LeftOut.TIME_DISPUTED: "This forecast is not scored until you decide about the report time",
    LeftOut.NOT_REPORTED_YET: "The result is not known yet",
    LeftOut.RESULT_MISSING: "The result is not recorded yet",
    LeftOut.DOES_NOT_MATCH: "The recorded result does not fit the question of this forecast",
}


MAKERS = {"anthropic": "Anthropic", "openrouter": "OpenRouter"}


class CannotLookBack(Exception):
    """The message is for the owner. The word is for programs, if there is one that fits."""

    def __init__(
        self, text: str, word: BlockedBy | None = None, shortage: Shortage | None = None
    ) -> None:
        super().__init__(text)
        self.word = word
        self.shortage = shortage

    @classmethod
    def because_of(cls, obstacle: Obstacle) -> "CannotLookBack":
        return cls(obstacle.text, obstacle.word, obstacle.shortage)


@dataclass(frozen=True)
class Cost:
    usual_usd: Decimal
    at_most_usd: Decimal


@dataclass(frozen=True)
class Prepared:
    """Everything that is needed to start one. It was read at one moment before."""

    candidate: Candidate
    model: str
    material: Material
    prompt: Prompt
    cost: Cost


@dataclass(frozen=True)
class Reader:
    """The one agent that looks back."""

    model: str

    def __str__(self) -> str:
        return f"The model {self.model}"


class LookBackCaller(PaidCalls[Reader]):
    """Sends the requests of one look back."""

    CUT_OFF = "The look back ended before the answer came"

    def __init__(self, look_back_id: int, tools: Tools, budget: Budget) -> None:
        super().__init__(tools, budget)
        self.look_back_id = look_back_id

    async def _open(self, agent: Reader, reserved: Decimal) -> int:
        async with self.tools.sessions.begin() as session:
            status = await session.scalar(
                select(LookBack.status)
                .where(LookBack.id == self.look_back_id)
                # It cannot end until this call is written, as for a run.
                .with_for_update(read=True)
            )
            if status != LookBackStatus.RUNNING:
                raise RunStopped("The look back was ended while it was working")
            call = LookBackCall(look_back_id=self.look_back_id, reserved_usd=reserved)
            session.add(call)
            await session.flush()
            return call.id

    async def _close(self, call_id: int, **results: Any) -> None:
        async with self.tools.sessions.begin() as session:
            await session.execute(
                update(LookBackCall).where(LookBackCall.id == call_id).values(results)
            )

    async def _give_up(self, agent: Reader) -> None:
        """There is nobody else to wait for. The look back itself says what went wrong."""


class LookBackDesk(Background):
    WHAT = "Look back"
    INTERRUPTED = "The service stopped during this look back"

    def __init__(self, tools: Tools, most_usd: Decimal) -> None:
        super().__init__(tools)
        self._most_usd = most_usd  # What one may spend, as for a run.

    async def prepare(
        self, forecast_id: int, model: str, most_usd: Decimal | None = None
    ) -> Prepared:
        """Reads everything and works out the cost, which can be held to less than what one may
        spend anyway. Nothing is spent and nothing written."""
        prices = await self._read_prices(model)
        async with self.tools.sessions() as session:
            await one_moment(session)
            subject = await session.scalar(
                select(Forecast.event_id).where(Forecast.id == forecast_id)
            )
            if subject is None:
                raise CannotLookBack("No forecast with this id")
            found = (await find_candidates(session, [subject]))[subject]
            candidate = next((one for one in found if one.forecast.id == forecast_id), None)
            if candidate is None:
                raise CannotLookBack(
                    "This forecast is not scored, so there is nothing to look back on"
                )
            if isinstance(candidate.judged, LeftOut):
                raise CannotLookBack(NOT_SCORED[candidate.judged])
            material = await gather(session, candidate, candidate.judged)
        prompt = build_prompt(material)
        cost = self._work_out(
            prices, model, usual=prompt.size, longest=prompt.size, most_usd=most_usd
        )
        return Prepared(candidate, model, material, prompt, cost)

    async def foresee(self, model: str) -> Cost:
        """What each one costs with this model, before it is known what about."""
        return self._work_out(
            await self._read_prices(model),
            model,
            usual=USUAL_PROMPT_BYTES,
            longest=LONGEST_PROMPT_BYTES,
        )

    async def start(
        self, prepared: Prepared, *, by_itself: bool = False, seen_usd: Decimal | None = None
    ) -> int:
        """The number of the new look back. Raises CannotLookBack if it may not start, also if it
        can cost more by now than the owner has seen."""
        most = prepared.cost.at_most_usd
        if seen_usd is not None and _cents(most) > _cents(seen_usd):
            raise CannotLookBack(
                f"Nothing has started, because the price has risen: this can now cost up to "
                f"${_cents(most):,}, and not ${_cents(seen_usd):,}. Press again if you agree"
            )
        look_back = _new_row(prepared, by_itself=by_itself)
        try:
            async with self.tools.sessions.begin() as session:
                await self._refuse(session, prepared, by_itself=by_itself)
                session.add(look_back)
        except IntegrityError as error:
            if error_code(error) == UNIQUE_VIOLATION:  # Two buttons, or a button and the loop.
                raise CannotLookBack("Somebody has just started to look back on this") from None
            raise
        self._begin(look_back.id, self._work(look_back.id, prepared))
        return look_back.id

    async def end_open(self, error: str, number: int | None = None) -> None:
        async with self.tools.sessions.begin() as session:
            failed = update(LookBack).where(LookBack.status == LookBackStatus.RUNNING)
            ended = select(LookBack.id).where(LookBack.status != LookBackStatus.RUNNING)
            if number is not None:
                failed = failed.where(LookBack.id == number)
                ended = ended.where(LookBack.id == number)
            await session.execute(failed.values(status=LookBackStatus.FAILED, error=error))
            # Nobody will learn what these cost, so they count in full.
            await session.execute(
                update(LookBackCall)
                .where(LookBackCall.cost_usd.is_(None), LookBackCall.look_back_id.in_(ended))
                .values(cost_usd=LookBackCall.reserved_usd, cost_known=False, error=error)
            )

    async def _read_prices(self, model: str) -> Prices:
        provider, name = split_model(model)
        if provider not in self.tools.providers:
            raise CannotLookBack(
                f"No API key is set for {MAKERS.get(provider, provider)}", BlockedBy.NO_KEY
            )
        try:
            async with asyncio.timeout(TIME_LIMIT):
                return await self.tools.providers[provider].prices(name)
        except TimeoutError:
            raise CannotLookBack("The price list did not come in time. Try again") from None
        except ProviderError as error:
            raise CannotLookBack(str(error), BlockedBy.NO_PRICE) from None

    def _work_out(
        self,
        prices: Prices,
        model: str,
        *,
        usual: int,
        longest: int,
        most_usd: Decimal | None = None,
    ) -> Cost:
        """At most: every answer that may be asked for costs all that it can. Or what one run may
        spend, if that is less."""
        one = usd(prices.ceiling(longest, MAX_OUTPUT_TOKENS))
        if one > self._most_usd:
            raise CannotLookBack(
                f"One answer of {model} could cost up to {exact(one)}, more than the "
                f"{exact(self._most_usd)} that is the limit per run in the settings",
                BlockedBy.OVER_RUN_BUDGET,
            )
        most = self._most_usd if most_usd is None else min(most_usd, self._most_usd)
        if one > most:
            raise CannotLookBack(
                f"One answer about this forecast could cost up to {exact(one)}, more than the "
                f"{exact(most)} that the switch names. The button still works",
                BlockedBy.OVER_RUN_BUDGET,
            )
        return Cost(
            usual_usd=usd(prices.usual.cost(usual // BYTES_PER_TOKEN, usual_output(prices))),
            at_most_usd=min(ANSWERS * one, most),
        )

    async def _refuse(self, session: AsyncSession, prepared: Prepared, *, by_itself: bool) -> None:
        """Looks again at all that may have changed since the prompt was built."""
        limit, providers = prepared.cost.at_most_usd, self.tools.providers
        if obstacle := await take_turn(session, {prepared.model}, limit, providers, WHAT):
            raise CannotLookBack.because_of(obstacle)
        forecast = prepared.candidate.forecast
        # One start at a time for each forecast, so that the next one sees this one running. A
        # correction does not wait for it. One that comes only now makes this one about the
        # earlier result, as if it had come a moment later.
        await session.execute(
            select(Forecast.id).where(Forecast.id == forecast.id).with_for_update(key_share=True)
        )
        newest = await newest_results(session, [forecast.event_id])
        result = newest[forecast.event_id, prepared.candidate.question]
        if result.id != prepared.material.result.id:
            raise CannotLookBack("The result has just been corrected. Try again")
        running = await session.scalar(
            select(func.count()).where(
                LookBack.forecast_id == forecast.id, LookBack.status == LookBackStatus.RUNNING
            )
        )
        if running:
            raise CannotLookBack("Somebody has just started to look back on this")
        if by_itself:
            state = await switch.read(session)
            if not state.is_on or state.model != prepared.model:
                raise CannotLookBack("The switch has just been changed")
            if await tried(session, forecast.id, result, prepared.model):
                raise CannotLookBack("This result was looked back on already")

    async def _work(self, look_back_id: int, prepared: Prepared) -> None:
        budget = Budget(prepared.cost.at_most_usd, WHAT)
        caller = LookBackCaller(look_back_id, self.tools, budget)
        explanation = await caller.ask(
            Reader(prepared.model),
            prepared.prompt,
            lambda text: read_answer(text, prepared.material),
        )
        async with self.tools.sessions.begin() as session:
            await session.execute(
                update(LookBack)
                .where(LookBack.id == look_back_id, LookBack.status == LookBackStatus.RUNNING)
                .values(status=LookBackStatus.DONE, **_columns(explanation))
            )


async def tried(
    session: AsyncSession, forecast_id: int, result: Result | PriceResult, model: str
) -> bool:
    """Whether anybody has looked back on this result, whatever came of it. A fake model that
    only showed how it looks takes nothing away from a real one."""
    column = LookBack.price_result_id if isinstance(result, PriceResult) else LookBack.result_id
    found = select(LookBack.id).where(LookBack.forecast_id == forecast_id, column == result.id)
    if not is_fake(model):
        found = found.where(~LookBack.model.startswith(f"{Fake.name}:", autoescape=True))
    return await session.scalar(found.limit(1)) is not None


def _cents(amount: Decimal) -> Decimal:
    """As the page shows what something costs at most."""
    return amount.quantize(Decimal("0.01"), ROUND_UP)


def _new_row(prepared: Prepared, *, by_itself: bool) -> LookBack:
    result, material = prepared.material.result, prepared.material
    about_price = prepared.candidate.question is Question.CLOSES_ABOVE
    return LookBack(
        forecast_id=prepared.candidate.forecast.id,
        result_id=None if about_price else result.id,
        price_result_id=result.id if about_price else None,
        by_itself=by_itself,
        model=prepared.model,
        prompt_version=LOOK_BACK_VERSION,
        limit_usd=prepared.cost.at_most_usd,
        call=material.call,
        later_documents=len(material.later),
        day_was_over=material.day_was_over,
        status=LookBackStatus.RUNNING,
    )


def _columns(explanation: Explanation) -> dict[str, Any]:
    idea = explanation.idea
    return {
        "explanation": explanation.text,
        "cause": explanation.cause,
        "points": explanation.points,
        "points_dropped": explanation.dropped,
        "idea_change": idea.change if idea else None,
        "idea_agent": idea.agent if idea else None,
        "idea_effect": idea.effect if idea else None,
    }
