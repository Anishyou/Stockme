"""Applies what a message asks for to the agents of a draft."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic import TypeAdapter, ValidationError

from stockme.api.schemas import LineupAgentIn, LineupIn, Model
from stockme.chat.phrases import count, listed, many, quote
from stockme.chat.understand import Change, How, ModelChoice, Target, Wishes
from stockme.config import Settings
from stockme.forecasting.pipeline import ANALYSTS
from stockme.models import Role
from stockme.providers import PROVIDERS

# A lineup has no limit, its spending has. A draft has one, so that a single sentence
# cannot make the service build millions of agents.
MOST_AGENTS = 1000
# As in the product brief: ten agents.
DEFAULT_COUNTS = {role: 1 for role in Role} | {Role.JUDGE: 5}
NAMES = {
    Role.FILINGS: "filings analyst",
    Role.NEWS: "news analyst",
    Role.NUMBERS: "numbers analyst",
    Role.BULL: "bull",
    Role.BEAR: "bear",
    Role.JUDGE: "judge",
}
A_MODEL = TypeAdapter(Model)


class Defaults:
    """The models of a new draft. Wrong ones in the settings stop the service from starting."""

    def __init__(self, settings: Settings) -> None:
        self.model = A_MODEL.validate_python(settings.default_model)
        self.judges = [A_MODEL.validate_python(model) for model in settings.judge_models]

    def models(self, role: Role) -> list[str]:
        return self.judges if role is Role.JUDGE else [self.model]

    def lineup(self) -> LineupIn:
        return build_lineup(
            {role: _in_turn(self.models(role), n) for role, n in DEFAULT_COUNTS.items()}
        )


@dataclass
class Edited:
    lineup: LineupIn
    done: list[str] = field(default_factory=list)  # What changed, in plain words.
    problems: list[str] = field(default_factory=list)


def build_lineup(models: dict[Role, list[str]], name: str | None = None) -> LineupIn:
    agents = [
        LineupAgentIn.model_construct(role=role, model=model)
        for role in Role
        for model in models.get(role, ())
    ]
    return LineupIn(name=name or describe(Counter(agent.role for agent in agents)), agents=agents)


def describe(counts: Counter[Role]) -> str:
    """Such as '3 analysts, 1 bull, 1 bear, 5 judges'."""
    parts = []
    if all(counts[role] == 1 for role in ANALYSTS):
        parts.append("3 analysts")
        counts = Counter({role: n for role, n in counts.items() if role not in ANALYSTS})
    parts += [count(counts[role], NAMES[role]) for role in Role if counts[role]]
    return ", ".join(parts)


def edit(current: LineupIn | None, wishes: Wishes, defaults: Defaults) -> Edited:
    """Without a current lineup, it starts from the default one."""
    follow_up = current is not None
    current = current or defaults.lineup()
    models: dict[Role, list[str]] = {role: [] for role in Role}
    for agent in current.agents:
        models[agent.role].append(agent.model)
    before = Counter({role: len(models[role]) for role in Role})
    problems: list[str] = []

    after = _count_agents(before, wishes, problems)
    if after != before:
        for role in Role:
            models[role] = _resize(models[role], after[role], defaults.models(role))
    done = [
        f"{NAMES[role].capitalize()}s: {after[role]:,}, before {before[role]:,}."
        for role in Role
        if after[role] != before[role] and follow_up
    ]
    added = Counter[Role]()
    for change in wishes.changes:
        if change.how is How.ADD:
            added.update(dict.fromkeys(change.roles, change.number // len(change.roles)))
    for choice, names, roles in _choices(wishes.models, after, problems):
        if choice.joining and after == before:
            continue  # Nobody joins, and why has been said.
        for role in roles:
            stay = max(after[role] - added[role], 0) if choice.joining else 0
            models[role][stay:] = _in_turn(names, after[role] - stay)
        everyone = all(role in roles for role in Role if after[role])
        whom = "all agents" if everyone else listed(f"{NAMES[role]}s" for role in roles)
        whom = f"new {whom}" if choice.joining else whom
        done.append(f"{whom[0].upper()}{whom[1:]} now use {listed(names[:5])}.")

    if after == before and not done:
        return Edited(current, [], problems)  # In the order that its agents have.
    # A name that describes the agents has to follow them. One that was given stays.
    named = current.name != describe(before)
    return Edited(build_lineup(models, current.name if named else None), done, problems)


def _count_agents(before: Counter[Role], wishes: Wishes, problems: list[str]) -> Counter[Role]:
    after = Counter(before)
    if wishes.single_agent:
        after = Counter({Role.JUDGE: 1})
    wanted: set[Role] = set()
    for change in wishes.changes:
        wanted.update(_apply(after, change, problems))
    if wishes.nobody_else:
        keep = wanted | ({Role.JUDGE} if wishes.single_agent else set())
        for role in set(Role) - keep:
            after[role] = 0

    if after[Role.JUDGE] < 1:
        problems.append("A lineup needs at least one judge, so the judges stay as they were.")
        after[Role.JUDGE] = max(before[Role.JUDGE], 1)
    if (total := after.total()) > MOST_AGENTS:
        problems.append(
            f"I can draft up to {MOST_AGENTS:,} agents, not {many(total)}, so the numbers stay "
            "as they were."
        )
        return before
    return Counter({role: after[role] for role in Role})


def _apply(after: Counter[Role], change: Change, problems: list[str]) -> set[Role]:
    """Returns the roles that are to be there."""
    number, left_over = divmod(change.number, len(change.roles))
    if left_over:
        problems.append(
            "There are three kinds of analysts: filings, news and numbers. Please say how many "
            "of each you want."
        )
        return set(change.roles)
    for role in change.roles:
        if change.how is How.SET:
            after[role] = number
        elif change.how is How.ADD:
            after[role] += number
        elif change.how is How.PRESENT:
            after[role] = max(after[role], 1)
        elif number > after[role]:
            problems.append(
                f"I cannot remove {many(number)} of {count(after[role], NAMES[role])}, "
                "so they stay."
            )
        else:
            after[role] -= number
    return {role for role in change.roles if after[role]}


def _choices(
    choices: Sequence[ModelChoice], counts: Counter[Role], problems: list[str]
) -> list[tuple[ModelChoice, list[str], list[Role]]]:
    """Each with its valid models and the roles it is for. Those for everybody come first."""
    named = {role for choice in choices if isinstance(choice.whom, tuple) for role in choice.whom}
    found = []
    for choice in sorted(choices, key=lambda choice: choice.whom is not Target.ALL):
        try:
            models = [A_MODEL.validate_python(model) for model in choice.models]
        except ValidationError:
            providers = listed(sorted(provider.name for provider in PROVIDERS))
            problems.append(
                f"I cannot use {quote(' and '.join(choice.models))}. A model is written "
                f"provider:model, and the providers are {providers}."
            )
            continue
        if choice.whom is Target.ALL:
            roles = list(Role)
        elif choice.whom is Target.REST:
            roles = [role for role in Role if role not in named]
        else:
            roles = [role for role in Role if role in choice.whom]
        if roles := [role for role in roles if counts[role]]:
            found.append((choice, models, roles))
    return found


def _resize(models: list[str], number: int, defaults: list[str]) -> list[str]:
    """Agents that join go on with the models of their role, in turn."""
    if number <= len(models):
        return models[:number]
    if models == _in_turn(defaults, len(models)):
        return _in_turn(defaults, number)
    others = list(dict.fromkeys(models))
    return models + _in_turn(others, number - len(models))


def _in_turn(models: Sequence[str], number: int) -> list[str]:
    return [models[place % len(models)] for place in range(number)]
