"""Applies what a message asks for to the agents of a draft."""

import re
from collections import Counter
from collections.abc import Sequence
from copy import copy

from pydantic import TypeAdapter, ValidationError

from stockme.api.schemas import LineupAgentIn, LineupIn, Model
from stockme.chat.phrases import count, listed, many, quote, some
from stockme.chat.understand import Change, How, Refused, Wishes
from stockme.config import Settings
from stockme.forecasting.pipeline import ANALYSTS, DEBATERS, FIRST_STAGE
from stockme.models import Role
from stockme.providers import PROVIDERS, Anthropic, is_fake, split_model

# A lineup has no limit, its spending has. A draft has one, so that a single sentence
# cannot make the service build millions of agents.
MOST_AGENTS = 1000
MODEL_EXAMPLES = '"anthropic:claude-opus-5-6" or "openrouter:vendor/model"'
# The ten agents of the product brief, and one that compares two reports.
DEFAULT_COUNTS = {role: 1 for role in Role} | {Role.JUDGE: 5}
NAMES = {
    Role.FILINGS: "filings analyst",
    Role.NEWS: "news analyst",
    Role.NUMBERS: "numbers analyst",
    Role.CHANGES: "changes analyst",
    Role.BULL: "bull",
    Role.BEAR: "bear",
    Role.JUDGE: "judge",
}
A_MODEL = TypeAdapter(Model)
Models = dict[Role, list[str]]  # Of the agents of each role.

# What "Use Claude for all agents" makes of a team, by role and in turn. The analysts read the
# most by far, so they get the cheapest model. The judges get three different ones: the middle
# answer of several is worth more if they do not all think alike. See docs/specs/046.
_OPUS, _SONNET, _HAIKU = (
    f"{Anthropic.name}:{name}"
    for name in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5")
)
CLAUDE_TEAM: Models = (
    {role: [_HAIKU] for role in FIRST_STAGE}
    | {role: [_SONNET] for role in DEBATERS}
    | {Role.JUDGE: [_OPUS, _SONNET, _HAIKU]}
)


class Defaults:
    """The models of a new draft. Wrong ones in the settings stop the service from starting."""

    def __init__(self, settings: Settings) -> None:
        model = A_MODEL.validate_python(settings.default_model)
        self._models: Models = {role: [model] for role in Role}
        self._models[Role.JUDGE] = [A_MODEL.validate_python(m) for m in settings.judge_models]

    def models(self, role: Role) -> list[str]:
        return self._models[role]

    def beside(self, agents: Sequence[LineupAgentIn]) -> "Defaults":
        """For agents that join these. No fake one slips into a team that is real."""
        fakes = [role for role, models in self._models.items() if any(map(is_fake, models))]
        if not agents or not fakes or any(is_fake(agent.model) for agent in agents):
            return self
        if all(split_model(agent.model)[0] == Anthropic.name for agent in agents):
            real = CLAUDE_TEAM
        else:
            real = {role: [_nearest(role, agents)] for role in fakes}
        joined = copy(self)
        joined._models = self._models | {role: real[role] for role in fakes}
        return joined

    def lineup(self) -> LineupIn:
        return build_lineup(
            {role: _in_turn(self.models(role), n) for role, n in DEFAULT_COUNTS.items()}
        )


def _nearest(role: Role, agents: Sequence[LineupAgentIn]) -> str:
    """The model of an agent with a like task, or else of any."""
    like = next((roles for roles in (FIRST_STAGE, DEBATERS) if role in roles), ())
    return next((agent.model for agent in agents if agent.role in like), agents[0].model)


# A name as describe() makes it.
OWN_NAME = re.compile(f"(?:(?:^|, )[0-9,]+ (?:analyst|{'|'.join(NAMES.values())})s?)+")


def build_lineup(models: Models, name: str | None = None) -> LineupIn:
    agents = [
        LineupAgentIn.model_construct(role=role, model=model)
        for role in Role
        for model in models.get(role, ())
    ]
    return LineupIn(name=name or describe(agents), agents=agents)


def describe(agents: Sequence[LineupAgentIn]) -> str:
    """Such as '4 analysts, 1 bull, 1 bear, 5 judges'."""
    counts = Counter(agent.role for agent in agents)
    parts = []
    # All kinds of them, or those that there were before one could compare reports.
    for kinds in (FIRST_STAGE, ANALYSTS):
        if all(counts[role] == 1 for role in kinds):
            parts.append(f"{len(kinds)} analysts")
            counts = Counter({role: n for role, n in counts.items() if role not in kinds})
            break
    parts += [count(counts[role], NAMES[role]) for role in Role if counts[role]]
    return ", ".join(parts)


def rename(lineup: LineupIn) -> LineupIn:
    """A name that describes the agents has to follow them. One that was given stays."""
    if not OWN_NAME.fullmatch(lineup.name):
        return lineup
    return lineup.model_copy(update={"name": describe(lineup.agents)})


def edit(current: LineupIn | None, wishes: Wishes, defaults: Defaults) -> LineupIn:
    """Without a current lineup, it starts from the default one. Raises Refused."""
    before = current or defaults.lineup()
    defaults = defaults.beside(before.agents)
    models: Models = {role: [] for role in Role}
    for agent in before.agents:
        models[agent.role].append(agent.model)
    old = {role: list(names) for role, names in models.items()}

    changes: dict[Role, list[Change]] = {role: [] for role in Role}
    for change in wishes.changes:
        for role in change.roles:
            changes[role].append(change)
    for role, wanted in changes.items():
        if wanted:
            models[role] = _change_role(role, models[role], wanted, defaults, first=current is None)
    if wishes.nobody_else or any(change.how is How.ALONE for change in wishes.changes):
        for role in Role:
            if not changes[role]:
                models[role] = []
    if not models[Role.JUDGE]:
        raise Refused("A team needs at least one judge.")
    if (total := sum(map(len, models.values()))) > MOST_AGENTS:
        raise _too_many(total)
    _choose_models(models, wishes)
    if models == old:
        return before  # In the order that its agents have.
    return build_lineup(models, None if OWN_NAME.fullmatch(before.name) else before.name)


def _change_role(
    role: Role, models: list[str], changes: list[Change], defaults: Defaults, *, first: bool
) -> list[str]:
    """Several changes of one role only go together as "2 judges on ... and 3 judges on ..."."""
    name = NAMES[role]
    how, now = changes[0].how, len(models)
    if len(changes) > 1 and not all(
        change.how is how and change.number and change.models for change in changes
    ):
        raise Refused(f"You say more than one thing about the {name}s. Which one counts?")
    if how in (How.PRESENT, How.ALONE):
        return models or _in_turn(defaults.models(role), 1)

    numbers = [_number_for(role, change, now) for change in changes]
    total = sum(numbers)
    after = {How.SET: total, How.ADD: now + total, How.REMOVE: now - total}[how]
    if after < 0:
        raise Refused(f"I cannot remove {many(total)} of {count(now, name)}.")
    if after > MOST_AGENTS:
        raise _too_many(after)
    own: list[str] = []
    for number, change in zip(numbers, changes, strict=True):
        if number and change.models:
            if number < len(change.models):
                raise _too_few(role, number, change.models)
            own += _in_turn(check(change.models), number)
    if own and how is How.SET:
        # "One judge on fake:a" could also be about one of the judges that are there.
        if not first and total < now:
            raise Refused(
                f"There are {count(now, name)} now. Please say what each of them uses, such as "
                '"2 judges on fake:one and 3 judges on fake:two", or change their number first.'
            )
        return own
    if own:
        return models + own
    return _resize(models, after, defaults.models(role))


def _number_for(role: Role, change: Change, now: int) -> int:
    name, kinds = NAMES[role], len(change.roles)
    if change.number is not None:
        if change.number % kinds:
            raise Refused(
                "There are four kinds of analysts: filings, news, numbers and changes. Please "
                "say how many of each you want."
            )
        return change.number // kinds
    if change.how is How.SET:  # "A judge".
        if kinds > 1 or now > 1:
            raise Refused(f"There are {count(now, name)} now. How many do you want?")
        return 1
    if change.article:
        if kinds > 1:
            raise Refused("Which kind of analyst: filings, news, numbers or changes?")
        return 1
    if change.how is How.ADD:  # "Add the bear" brings it back.
        if now:
            raise Refused(f"The draft already has {count(now, name)}. How many do you want to add?")
        return 1
    if now > 1:
        if role is Role.JUDGE:
            raise Refused(
                f"There are {count(now, name)} now, and one has to stay. How many do you want to "
                f'remove? You can write "remove {now - 1} judges" or "set the judges to 1".'
            )
        raise Refused(
            f"There are {count(now, name)} now. How many do you want to remove? "
            f'For all of them, write "without {name}s".'
        )
    return now


def _choose_models(models: Models, wishes: Wishes) -> None:
    given = {role for change in wishes.changes if change.models for role in change.roles}
    counted = {role for change in wishes.changes for role in change.roles}
    explicit = {role for target, _ in wishes.models if isinstance(target, tuple) for role in target}
    chosen = set(given)
    for_many = False
    for target, names in wishes.models:
        valid = check(names)
        if isinstance(target, tuple):
            roles = set(target)
            if gone := [NAMES[role] for role in Role if role in roles and not models[role]]:
                raise Refused(f"There is no {listed(gone, 'or')} in this draft.")
            twice = bool(roles & chosen)
        else:
            # "All on fake:a, the judges on fake:b" is clear, but not the other way round.
            twice = for_many or (target != "rest" and bool(chosen))
            roles = set(Role) - explicit - (counted if target == "rest" else set())
            for_many = True
            # "Remove 2 judges, the rest on fake:b": the other judges, or all other roles?
            stepped = {
                role
                for change in wishes.changes
                if change.how in (How.ADD, How.REMOVE)
                for role in change.roles
                if models[role]
            }
            if target == "rest" and stepped:
                unclear = listed(f"{NAMES[role]}s" for role in Role if role in stepped)
                raise Refused(
                    'Does "the rest" mean all other roles, or the other '
                    f"{unclear} as well? Please name the roles, such as "
                    '"analysts, bulls and bears on fake:one" or "judges on fake:one".'
                )
            if not any(models[role] for role in roles):
                raise Refused("There is nobody left for that model.")
        if twice:
            raise Refused("You name more than one model for the same agents.")
        chosen |= roles
        for role in Role:  # In this order, so that a refusal always names the same one.
            if role not in roles:
                continue
            if 0 < len(models[role]) < len(valid):
                raise _too_few(role, len(models[role]), valid)
            models[role] = _in_turn(valid, len(models[role]))


def check(names: Sequence[str]) -> list[str]:
    try:
        return [A_MODEL.validate_python(name) for name in names]
    except ValidationError:
        providers = listed(sorted(provider.name for provider in PROVIDERS))
        raise Refused(
            f"I cannot use {some([quote(name) for name in names])}. A model is written "
            f"provider:model, such as {MODEL_EXAMPLES}, and the providers are {providers}."
        ) from None


def _too_few(role: Role, number: int, models: Sequence[str]) -> Refused:
    return Refused(f"{count(number, NAMES[role])} cannot use {len(models)} models.")


def _too_many(number: int) -> Refused:
    return Refused(f"I can draft up to {MOST_AGENTS:,} agents, not {many(number)}.")


def differences(before: LineupIn, after: LineupIn) -> list[str]:
    """Such as "7 judges instead of 5". Read off the result, so it cannot claim anything else."""
    said = []
    for role in Role:
        old, new = (
            [a.model for a in lineup.agents if a.role == role] for lineup in (before, after)
        )
        if old == new:
            continue
        if not new:
            said.append(f"no {NAMES[role]}")
            continue
        used = Counter(new)
        groups = some([f"{number:,} on {model}" for model, number in used.items()])
        number = count(len(new), NAMES[role])
        if not old:
            said.append(
                f"{number} on {new[0]} instead of none"
                if len(used) == 1
                else f"{number} instead of none: {groups}"
            )
            continue
        if len(old) != len(new):
            said.append(f"{number} instead of {len(old):,}")
        if new[: len(old)] != old[: len(new)] or set(new) - set(old):
            plural = "s" * (len(new) > 1)
            said.append(
                f"{NAMES[role]}{plural} on {new[0]}"
                if len(used) == 1
                else f"{NAMES[role]}s: {groups}"
            )
    return said


def _resize(models: list[str], number: int, defaults: list[str]) -> list[str]:
    """Agents that join go on with the models of their role, in turn."""
    if number <= len(models):
        return models[:number]
    if models == _in_turn(defaults, len(models)):
        return _in_turn(defaults, number)
    return models + _in_turn(list(dict.fromkeys(models)), number - len(models))


def _in_turn(models: Sequence[str], number: int) -> list[str]:
    return [models[place % len(models)] for place in range(number)]
