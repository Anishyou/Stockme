import type { Lineup } from "../api/types";
import { inShort } from "../lab/teams";
import { apart, count, plain } from "../lib/words";
import { agentsOf, modelsOf } from "../run/lineup";

/**
 * A saved team in a list to choose from. Lists cut the end off where there is no room, so what tells
 * teams apart comes first: the number, the models of the judges, and how many judges there are.
 */
export function teamOption({ id, name, agents, made_from: madeFrom, dropped }: Lineup, prompt = ""): string {
  const judges = agentsOf(agents, "judge");
  const front = [`Team ${id}`, dropped ? "dropped" : "", prompt].filter(Boolean).join(", ");
  const what = [inShort(modelsOf(judges)), count(judges.length, "judge"), madeFrom ? "your instruction" : ""];
  return `${front}: ${what.filter(Boolean).join(", ")}. ${apart(plain(name))}`;
}
