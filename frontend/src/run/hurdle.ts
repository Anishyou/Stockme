import type { Agent, Budget, NewDocument } from "../api/types";
import { isMore } from "../lib/decimal";
import { isFake } from "./lineup";
import { SET_BUDGET, storedOf } from "./serviceWords";
import type { DraftCheck } from "./useDraftCheck";

/** What keeps a draft from starting. */
export interface Hurdle {
  kind: "document" | "budget" | "refused" | "checking" | "unchecked";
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
}

export const isFree = (agents: Agent[]) => agents.every((agent) => isFake(agent.model));

const isZero = (amount: string) => !/[1-9]/.test(amount);

const NO_BUDGET =
  "These models cost money, and there is no monthly budget yet. Until you set one, only free fake agents can run.";

/** The API lets paid models run only with a monthly budget above nothing. */
export function budgetHurdle(agents: Agent[], budget: Budget): string | null {
  if (isFree(agents)) return null;
  if (budget.limit_usd === null) return NO_BUDGET;
  if (isZero(budget.limit_usd)) {
    return "These models cost money, and the monthly budget is $0. Raise it, or use free fake agents.";
  }
  return null;
}

export const figuresOf = (check: DraftCheck) =>
  check.state === "checked" || check.state === "failed" ? check.estimate : null;

/** All that is in the way of a start, the first step first. */
export function hurdlesOf({ agents, documents, budget, check }: Draft): Hurdle[] {
  const hurdles: Hurdle[] = [];
  const add = (kind: Hurdle["kind"], text: string) => hurdles.push({ kind, text });
  const free = isFree(agents);

  const stored = documents.length === 0 ? storedOf(figuresOf(check)) : null;
  if (stored === "none") {
    add(
      "document",
      "Nothing recent is stored about this company, so the agents have nothing to read. Add a document by hand.",
    );
  } else if (stored === "too long") {
    add("document", "The stored documents are all too long for a run. Add a shorter one by hand.");
  }

  const refusal = check.state === "checked" && !check.can_start ? check : null;
  const aboutLimit = refusal?.reason?.includes(SET_BUDGET) ?? false;
  const noBudget = (budget && budgetHurdle(agents, budget)) ?? (aboutLimit ? NO_BUDGET : null);
  if (noBudget) add("budget", noBudget);
  if (refusal && !(noBudget && aboutLimit)) {
    // Another limit helps if the month has no room left for the budget of a run.
    const full = !free && budget && isMore(refusal.estimate.budget_usd, budget.left_usd);
    add(
      full && !noBudget ? "budget" : "refused",
      refusal.reason ?? "The service says that this cannot start.",
    );
  }

  // What costs money waits until its price is on the screen, and stored documents until it is
  // clear that there are any. Free agents with documents of their own need not wait.
  if (check.state === "checking" && !(free && documents.length > 0)) {
    add("checking", "Working out the cost");
  } else if (!free && check.state === "failed") {
    add("unchecked", check.reason);
  } else if (!free && check.state === "none") {
    add("unchecked", "This server cannot work out a cost, so only free fake agents can start from here.");
  }
  return hurdles;
}
