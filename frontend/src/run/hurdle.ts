import type { Agent, Budget, Estimate, NewDocument } from "../api/types";
import { isMore, usd } from "../lib/decimal";
import { isFake } from "./lineup";
import type { DraftCheck } from "./useDraftCheck";

/** What keeps a draft from starting. */
export interface Hurdle {
  kind: "document" | "budget" | "key" | "refused" | "typing" | "checking" | "unchecked" | "repeat";
  /** In plain words */
  text: string;
}

interface Draft {
  agents: Agent[];
  /** Added by hand. Without any, a run reads the stored ones. */
  documents: NewDocument[];
  /** Null if it is not known */
  budget: Budget | null;
  check: DraftCheck;
  /** The name of a model is only half written */
  typing: boolean;
  /** Which agents these are. The service names those of a new draft. */
  knowsTeam: boolean;
  /** The words about a run that will not be scored, once the user wants it all the same */
  confirmed: string | null;
}

export const isFree = (agents: Agent[]) => agents.every((agent) => isFake(agent.model));

const NOTHING_TO_READ = {
  nothing_stored:
    "Nothing recent is stored about this company, so the agents have nothing to read. Add a document by hand.",
  all_too_long: "The stored documents are all too long for a run. Add a shorter one by hand.",
};

/** The service names addresses of its own API in these cases, which help nobody here. */
const REPORTED =
  "The source of the earnings dates says that this report is already out, so it can no longer be forecast. If that was another report, the report time here is wrong.";
const noBudget = (budget: Budget | null) =>
  budget?.limit_usd != null && !/[1-9]/.test(budget.limit_usd)
    ? "These models cost money, and the monthly budget is $0. Raise it, or use free fake agents."
    : "These models cost money, and there is no monthly budget yet. Until you set one, only free fake agents can run.";

/**
 * Why agents that cost money could not start in this month. The service sets the whole budget of a
 * run aside, so it is not enough if the usual cost is left.
 */
export function shortOf(budget: Budget | null, figures: Estimate | null): string | null {
  if (budget === null) return null;
  if (budget.limit_usd === null || !/[1-9]/.test(budget.limit_usd)) {
    return `A run with Claude cannot start yet: ${budget.limit_usd === null ? "there is no monthly budget" : "the monthly budget is $0"}.`;
  }
  return figures && isMore(figures.budget_usd, budget.left_usd)
    ? `A run with Claude cannot start yet: it needs ${usd(figures.budget_usd)} free in the monthly budget, and only ${usd(budget.left_usd)} is left.`
    : null;
}

export const figuresOf = (check: DraftCheck) =>
  check.state === "checked" || check.state === "failed" ? check.estimate : null;

/** What a run without documents of its own would read now. Null if that is not known. */
export const readingOf = (check: DraftCheck) =>
  check.state === "checked" || check.state === "failed" ? check.reading : null;

/** The source says that the report is out, so the run would lock too late if that is right. */
const disputeOf = (check: DraftCheck) =>
  check.state === "checked" && check.counting?.word === "time_disputed" ? check.counting.text : null;

/** Warnings that no hurdle repeats. If the cost is not known, they only say why. */
export function warningsOf(check: DraftCheck): string[] {
  if (check.state !== "checked") return [];
  const { blocked_by, estimate, reading } = check;
  if (blocked_by === "no_key" || blocked_by === "no_price") return [];
  const warnings = estimate.warnings.filter((warning) => warning !== reading?.warning);
  const text = check.can_start ? disputeOf(check) : null;
  return text ? [...warnings, text] : warnings;
}

/** Why the run on the screen needs a yes: it costs money and will not be scored. */
export const repeatOf = (check: DraftCheck) =>
  check.state === "checked" && check.counting?.needs_confirmation ? check.counting.text : null;

/** Whether the run would be scored, unless it cannot start or this is said elsewhere. */
export function countingOf(check: DraftCheck, hurdles: Hurdle[]): string | null {
  if (check.state !== "checked" || !check.can_start || disputeOf(check)) return null;
  const text = check.counting?.text;
  return text != null && !hurdles.some((hurdle) => hurdle.text === text) ? text : null;
}

/** All that is in the way of a start, the first step first. */
export function hurdlesOf(draft: Draft): Hurdle[] {
  const { agents, documents, budget, check, typing, knowsTeam, confirmed } = draft;
  if (!knowsTeam) return [{ kind: "checking", text: "Loading the agents" }];
  const hurdles: Hurdle[] = [];
  const add = (kind: Hurdle["kind"], text: string) => hurdles.push({ kind, text });
  const free = isFree(agents);
  const refusal = check.state === "checked" && !check.can_start ? check : null;
  const word = refusal?.blocked_by;
  const why = refusal?.reason ?? "The service says that this cannot start.";

  // Nothing helps against a report that is out, so nothing else is asked for.
  if (word === "reported") return [{ kind: "refused", text: REPORTED }];
  if (word === "report_time_passed" || word === "deadline_passed") return [{ kind: "refused", text: why }];

  const problem = documents.length === 0 ? readingOf(check)?.problem : null;
  if (problem) add("document", NOTHING_TO_READ[problem]);
  if (word === "no_budget") add("budget", noBudget(budget));
  else if (refusal) add(word === "budget_too_low" ? "budget" : word === "no_key" ? "key" : "refused", why);
  if (typing) add("typing", "The model is not finished yet. Use it, or go back to the list.");

  // What costs money waits until its price is on the screen, and stored documents until it is
  // clear that there are any. Free agents with documents of their own need not wait.
  if (check.state === "checking" && !(free && documents.length > 0)) {
    add("checking", "Working out the cost");
  } else if (!free && check.state === "failed") {
    add("unchecked", check.reason);
  } else if (!free && check.state === "none") {
    add("unchecked", "This server cannot work out a cost, so only free fake agents can start from here.");
  }
  const repeat = repeatOf(check);
  if (repeat !== null && repeat !== confirmed) add("repeat", repeat);
  return hurdles;
}
