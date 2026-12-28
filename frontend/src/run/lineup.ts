import type { Agent, Role, SubjectKind } from "../api/types";
import { capital, count, inWords, list } from "../lib/words";

export const ANALYSTS = ["filings", "news", "numbers", "changes"] as const satisfies Role[];
export const DEBATERS = ["bull", "bear"] as const satisfies Role[];
export type Analyst = (typeof ANALYSTS)[number];
export type Debater = (typeof DEBATERS)[number];

/** The order in which they work, and in which a lineup is saved. */
export const ROLES: Role[] = [...ANALYSTS, ...DEBATERS, "judge"];

export const NAMES: Record<Role, string> = {
  filings: "Filings",
  news: "News",
  numbers: "Numbers",
  changes: "Changes",
  bull: "Bull",
  bear: "Bear",
  judge: "Judges",
};

const JOBS: Record<Role, string> = {
  filings: "Reads the latest company reports",
  news: "Finds what has happened since the last report",
  numbers: "Compares trends with the estimates",
  changes: "Finds what the company says differently in its newest report than in the one before",
  bull: "Builds the strongest case for a beat",
  bear: "Builds the strongest case against a beat",
  judge: "Each answers alone, without seeing the others or a prediction market",
};

const PRICE_JOBS: Partial<Record<Role, string>> = {
  filings: "Reads what company reports say that could move the share",
  news: "Finds events and dates that could move the share",
  numbers: "Checks which figures bear on what the company is worth",
  bull: "Builds the strongest case that it closes above",
  bear: "Builds the strongest case that it does not",
};

/** What a role does, which depends on what is asked */
export const jobOf = (role: Role, kind: SubjectKind) =>
  (kind === "price" && PRICE_JOBS[role]) || JOBS[role];

/** More than this makes the page slow to draw. The chat and the API take any number. */
export const MOST_BY_HAND = 999;

const FREE_MODELS: Record<Role, string[]> = {
  filings: ["fake:steady"],
  news: ["fake:steady"],
  numbers: ["fake:steady"],
  changes: ["fake:steady"],
  bull: ["fake:steady"],
  bear: ["fake:steady"],
  judge: ["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"],
};

export const DEFAULT_AGENTS: Agent[] = ROLES.flatMap((role) =>
  FREE_MODELS[role].map((model) => ({ role, model })),
);

export const agentsOf = <T extends Agent>(agents: T[], role: Role) =>
  agents.filter((agent) => agent.role === role);

const distinct = (items: string[]) => [...new Set(items)];

export const modelsOf = (agents: Agent[]) => distinct(agents.map((agent) => agent.model));

export const inOrder = (agents: Agent[]) => ROLES.flatMap((role) => agentsOf(agents, role));

const withRole = (agents: Agent[], role: Role, models: string[]) =>
  inOrder([
    ...agents.filter((agent) => agent.role !== role),
    ...models.map((model) => ({ role, model })),
  ]);

/**
 * For the first agent of a role: a free one, but in a team without any, one that the others next to
 * it have. So no answer is made up in a team that is real.
 */
function modelsFor(agents: Agent[], role: Role): string[] {
  if (agents.some((agent) => isFake(agent.model))) return FREE_MODELS[role];
  const near = [ANALYSTS, DEBATERS].find((group) => group.some((one) => one === role)) ?? [];
  const beside = agents.find((agent) => near.some((one) => one === agent.role)) ?? agents[0];
  return beside ? [beside.model] : FREE_MODELS[role];
}

/** New agents take the models of their group in turn. A lineup keeps at least one judge. */
export function setCount(agents: Agent[], role: Role, wanted: number): Agent[] {
  const models = agentsOf(agents, role).map((agent) => agent.model);
  const rota = models.length > 0 ? distinct(models) : modelsFor(agents, role);
  // A group that the chat made larger can still lose one.
  const most = Math.max(MOST_BY_HAND, models.length);
  const size = Math.min(most, Math.max(role === "judge" ? 1 : 0, Math.trunc(wanted)));
  const next = Array.from({ length: size }, (_, i) => models[i] ?? rota[i % rota.length] ?? "");
  return withRole(agents, role, next);
}

/** For every agent of a role, or only for the one at this place in its group. */
export function setModel(agents: Agent[], role: Role, model: string, place?: number): Agent[] {
  const models = agentsOf(agents, role).map((agent, i) =>
    place === undefined || place === i ? model : agent.model,
  );
  return withRole(agents, role, models);
}

export const plain = ({ role, model }: Agent): Agent => ({ role, model });

export const isSame = (one: Agent[], other: Agent[]) =>
  JSON.stringify(one.map(plain)) === JSON.stringify(other.map(plain));

export const isFake = (model: string) => model.startsWith("fake:");

/** The same agents on other models. Several of a role take those of their role in turn. */
export function onModels(agents: Agent[], models: Partial<Record<Role, string[]>>): Agent[] {
  const seen: Partial<Record<Role, number>> = {};
  return agents.map(({ role, model }) => {
    const place = seen[role] ?? 0;
    seen[role] = place + 1;
    const rota = models[role] ?? [];
    return { role, model: rota[place % rota.length] ?? model };
  });
}

/** On the models that these had. If they are all real, on test models. */
export function onModelsOf(agents: Agent[], others: Agent[]): Agent[] {
  if (!others.some((agent) => isFake(agent.model))) return onModels(agents, FREE_MODELS);
  const models = Object.fromEntries(
    ROLES.map((role) => [role, agentsOf(others, role).map((agent) => agent.model)] as const).filter(
      ([, own]) => own.length > 0,
    ),
  );
  return onModels(agents, { ...FREE_MODELS, ...models });
}

/** "4 analysts, a bull, a bear and 5 judges" */
export function describe(agents: Agent[]): string {
  const size = (role: Role) => agentsOf(agents, role).length;
  const analysts = ANALYSTS.reduce((sum, role) => sum + size(role), 0);
  const one = (role: Debater) =>
    size(role) === 1 ? `a ${role}` : size(role) > 1 ? count(size(role), role) : "";
  return list(
    [
      analysts > 0 ? count(analysts, "analyst") : "",
      ...DEBATERS.map(one),
      count(size("judge"), "judge"),
    ].filter(Boolean),
  );
}

/**
 * What this team does, in one sentence for whoever sees it for the first time. Its size is only
 * named once it is known.
 */
export function teamAtWork(agents: Agent[], isKnown = true): string {
  const size = agents.length;
  const who = isKnown ? capital(count(size, "AI agent").replace(/^\d+/, inWords)) : "AI agents";
  const argues = agentsOf(agents, "bull").length > 0 && agentsOf(agents, "bear").length > 0;
  const does =
    size === 1
      ? "reads the news and locks in"
      : argues
        ? "read the news, argue for and against, and lock in"
        : "read the news and lock in";
  return `${who} ${does} a probability. Later it is compared with Polymarket and with what really happened.`;
}
