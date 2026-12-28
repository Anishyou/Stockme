import type { Lineup, Role } from "../api/types";
import { modelName } from "../lib/models";
import { list } from "../lib/words";
import { ROLES, agentsOf, isFake, modelsOf } from "../run/lineup";

/** "Claude Opus 5.6", "Claude Opus 5.6 and 2 more", "test models" */
export function inShort(models: string[]): string {
  if (models.every(isFake)) return models.length > 1 ? "test models" : "a test model";
  const names = [...new Set(models.map(modelName))];
  const [first = "", second = ""] = names;
  if (names.length < 3) return second ? `${first} and ${second}` : first;
  return `${first} and ${names.length - 1} more`;
}

const roleName = (lineup: Lineup, role: Role) =>
  role === "judge" && agentsOf(lineup.agents, role).length > 1 ? "judges" : role;

/** The judges first, since their answers are the forecast */
const BY_WEIGHT = [...ROLES].reverse();

/** For one team, what stands apart in it, the weightiest first: "judges on Claude Opus 5.6" */
function partsOf(lineup: Lineup, roles: Role[]): string[] {
  const all = modelsOf(lineup.agents);
  if (all.length === 1 || all.every(isFake)) return [inShort(all)];
  const groups = new Map<string, Role[]>();
  for (const role of roles) {
    const models = modelsOf(agentsOf(lineup.agents, role));
    const said = models.length > 0 ? inShort(models) : "nobody";
    groups.set(said, [...(groups.get(said) ?? []), role]);
  }
  return [...groups].map(([said, own]) => `${list(own.map((role) => roleName(lineup, role)))} on ${said}`);
}

/**
 * Which models tell teams apart that have the same name, by the number of the team. As few words as
 * it takes. A team that this does not tell apart is missing, and so are all if one is not known.
 */
export function whatDiffers(ids: number[], lineups: Lineup[]): Map<number, string> {
  const teams = [...new Set(ids)].map((id) => lineups.find((lineup) => lineup.id === id));
  const known = teams.filter((team) => team !== undefined);
  if (known.length < teams.length || known.length < 2) return new Map();
  const modelsIn = (team: Lineup, role: Role) =>
    JSON.stringify(agentsOf(team.agents, role).map(({ model }) => model));
  const roles = BY_WEIGHT.filter((role) => new Set(known.map((team) => modelsIn(team, role))).size > 1);
  const parts = known.map((team) => partsOf(team, roles));
  const most = Math.max(...parts.map((some) => some.length));
  let said: string[] = [];
  for (let n = 1; n <= most; n += 1) {
    said = parts.map((some) => some.slice(0, n).join(", "));
    if (new Set(said).size === said.length) break;
  }
  return new Map(
    known.flatMap((team, i): [number, string][] => {
      const own = said[i];
      return own && said.filter((other) => other === own).length === 1 ? [[team.id, own]] : [];
    }),
  );
}
