import type { Call, LookBack, LookBackCost, LookBackRefusal, Question, Role } from "../api/types";
import { usd, usdUp } from "../lib/decimal";
import { sentence } from "../lib/words";
import { withModelNames } from "../lib/models";
import { sideOf } from "../run/question";
import { NAMES, isFake } from "../run/lineup";

/** Where the switch and the causes stand in the Lab. The page of a forecast leads there. */
export const IN_LAB = "looking-back";
/** The fold with the tests in there, which opens for whoever comes with this address. */
export const TESTS_IN_LAB = "looking-back-tests";

export const TITLES: Record<Question, string> = {
  eps_beat: "The estimate",
  beats_index: "The index",
  closes_above: "The closing price",
};

/** "wrong call", by the same rule as the result above it: whoever could go either way before was
 * neither right nor wrong. */
export function verdictOf(call: Call, median: string): string {
  if (call === "no_call" || sideOf(median) === "either") return "too close to call";
  return call === "right" ? "right call" : "wrong call";
}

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
  if (cost.usual_usd === null || cost.at_most_usd === null) return "";
  const usual = usd(cost.usual_usd);
  const about = usual.startsWith("$") ? `about ${usual}` : usual;
  return `${each ? "Each one usually costs" : "It usually costs"} ${about}, and at most ${usdUp(cost.at_most_usd)}.`;
}

/** What it did cost. A call whose price nobody named counts with all that it could cost. */
export function spentText({ cost_usd: cost, cost_known: known, model }: LookBack): string {
  if (isFake(model)) return "It was free.";
  if (known) return `It cost ${usd(cost)}.`;
  return `Its exact cost is not known, so the most it could cost, ${usd(cost)}, was taken from the monthly budget.`;
}

type Shortage = NonNullable<LookBackRefusal["shortage"]>;

/** "the monthly budget of $20.00 has $0.40 left" */
export const leftText = ({ limit_usd: limit, left_usd: left }: Pick<Shortage, "limit_usd" | "left_usd">) =>
  `the monthly budget of ${usd(limit)} has ${usd(left)} left`;

const OF_THE_MODEL: LookBackRefusal["code"][] = ["no_key", "no_price", "over_run_budget"];

/** Why the button cannot be pressed */
export function refusalText({ code, text, shortage }: LookBackRefusal): string {
  if (shortage) {
    return `Not possible now: ${leftText(shortage)}, and this can cost up to ${usdUp(shortage.needed_usd)}.`;
  }
  const what = OF_THE_MODEL.includes(code) ? "Not possible with this model" : "Not possible now";
  return `${what}: ${inside(sentence(withModelNames(text)))}`;
}

/** Without the capital of its first word, unless that is a name */
const inside = (text: string) =>
  text.replace(/^(No|One|The|There|This)\b/, (word) => word.toLowerCase());
