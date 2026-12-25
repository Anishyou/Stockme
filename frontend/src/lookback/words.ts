import type { LookBack, LookBackCost, Question, Role } from "../api/types";
import { usd, usdUp } from "../lib/decimal";
import { NAMES, isFake } from "../run/lineup";

/** Where the switch and the causes stand in the Lab. The page of a forecast leads there. */
export const IN_LAB = "looking-back";

export const TITLES: Record<Question, string> = {
  eps_beat: "The estimate",
  beats_index: "The index",
  closes_above: "The closing price",
};

/** What was asked, for a list with all questions in it */
export const ASKED: Record<Question, string> = {
  eps_beat: "beats the estimate",
  beats_index: "beats the index",
  closes_above: "closes above the level",
};

const isRole = (agent: string): agent is Role => agent in NAMES;

/** "the news agent", "the judges", "the whole team" */
export function whoFor(agent: string): string {
  if (agent === "team") return "the whole team";
  if (agent === "judge") return "the judges";
  return isRole(agent) ? `the ${NAMES[agent].toLowerCase()} agent` : `the ${agent} agent`;
}

/** What it costs before it starts. A fake model is free, and says what that is worth. */
export function costText(cost: LookBackCost, model: string, each = false): string {
  if (isFake(model)) return "Free, because a test model makes its answer up.";
  const usual = usd(cost.usual_usd);
  const about = usual.startsWith("$") ? `about ${usual}` : usual;
  return `${each ? "Each one usually costs" : "It usually costs"} ${about}, and at most ${usdUp(cost.at_most_usd)}.`;
}

/** What it did cost. A call whose price nobody named counts with all that it could cost. */
export function spentText({ cost_usd: cost, cost_known: known, model }: LookBack): string {
  if (isFake(model)) return "It was free.";
  return known ? `It cost ${usd(cost)}.` : `It counts with ${usd(cost)}, because its exact cost is not known.`;
}
