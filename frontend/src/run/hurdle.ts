import type { Agent, Budget, NewDocument } from "../api/types";
import { isFake } from "./lineup";
import type { DraftCheck } from "./useDraftCheck";

/** What keeps a draft from starting. */
export interface Hurdle {
  kind: "document" | "budget" | "refused" | "checking" | "unchecked";
  /** In plain words */
  text: string;
}

interface Draft {
  agents: Agent[];
  documents: NewDocument[];
  needsDocuments: boolean;
  /** Null if it is not known */
  budget: Budget | null;
  check: DraftCheck;
}

export const isFree = (agents: Agent[]) => agents.every((agent) => isFake(agent.model));

const isZero = (amount: string) => !/[1-9]/.test(amount);

/** The API lets paid models run only with a monthly budget above nothing. */
export function budgetHurdle(agents: Agent[], budget: Budget): string | null {
  if (isFree(agents)) return null;
  if (budget.limit_usd === null) {
    return "These models cost money, and there is no monthly budget yet. Until you set one, only free fake agents can run.";
  }
  if (isZero(budget.limit_usd)) {
    return "These models cost money, and the monthly budget is $0. Raise it, or use free fake agents.";
  }
  return null;
}

/** Whatever costs money waits until its price is on the screen. Free agents need not wait. */
export function hurdleOf(draft: Draft): Hurdle | null {
  const { agents, documents, needsDocuments, budget, check } = draft;
  if (needsDocuments && documents.length === 0) {
    return { kind: "document", text: "The agents need at least one document to read." };
  }
  const free = isFree(agents);
  const noBudget = budget && budgetHurdle(agents, budget);
  if (noBudget) return { kind: "budget", text: noBudget };
  if (check.state === "checked" && !check.can_start) {
    return { kind: "refused", text: check.reason ?? "The service says that this cannot start." };
  }
  if (free || check.state === "checked") return null;
  if (check.state === "checking") return { kind: "checking", text: "Working out the cost" };
  return {
    kind: "unchecked",
    text:
      check.state === "failed"
        ? check.reason
        : "This server cannot work out a cost, so only free fake agents can start from here.",
  };
}
