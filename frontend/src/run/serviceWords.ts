import type { ChatAnswer, Estimate } from "../api/types";

/**
 * Some facts reach this page only inside sentences of the service. All words that it looks
 * for stand here, and a test checks that the service still writes them. If one is missed,
 * nothing breaks: the page is less exact or says something twice.
 */
export const STORED = "the agents get what is stored of this company now: ";
export const NONE_STORED = "No stored document of this company was published since";
export const ALL_TOO_LONG = "All documents stored since";
export const COST_UNKNOWN = "The cost is not known: ";
/** Means the form of this page, but the service can only name its own address. */
export const SET_BUDGET = "Set one with PUT /api/budget";
/** Stands before the reason of a refused start when the draft is checked */
const CANNOT = "This cannot start. ";
const ABOUT = "This draft is about ";
const FREE = "It costs nothing.";
const COST = ["It usually costs about ", " if no call has to be repeated."] as const;
const FAKE = " fake: free, but with made-up answers, so only good for a test.";
const NOT_YET = "Nothing starts until you confirm the draft.";
export const ALL_WORDS = [
  STORED,
  NONE_STORED,
  ALL_TOO_LONG,
  COST_UNKNOWN,
  SET_BUDGET,
  CANNOT,
  ABOUT,
  FREE,
  ...COST,
  FAKE,
  NOT_YET,
];

/** What a run without documents of its own would read now: "3 documents", or why nothing */
export type Stored = { amount: string } | "none" | "too long";

export function storedOf(estimate: Estimate | null): Stored | null {
  if (!estimate) return null;
  if (estimate.warnings.some((w) => w.startsWith(NONE_STORED))) return "none";
  if (estimate.warnings.some((w) => w.startsWith(ALL_TOO_LONG))) return "too long";
  const [, after] = estimate.assumptions.find((a) => a.includes(STORED))?.split(STORED) ?? [];
  const amount = /^[\d,]+ documents?/.exec(after ?? "")?.[0];
  return amount ? { amount } : null;
}

/** Warnings that no other line on the page repeats */
export const warningsBeside = (estimate: Estimate, reason: string | null): string[] =>
  estimate.warnings.filter(
    (warning) =>
      !warning.startsWith(NONE_STORED) &&
      !warning.startsWith(ALL_TOO_LONG) &&
      !reason?.includes(warning.replace(COST_UNKNOWN, "").replace(/\.$/, "")),
  );

/** Whether a refused start has just said the same as the check of the draft says after it */
export const alreadySaid = (problem: string | null, reason: string) =>
  problem?.includes(reason.replace(CANNOT, "").replace(/\.$/, "")) ?? false;

const plain = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const SAID_BY_PAGE = [
  new RegExp(plain(FREE)),
  new RegExp(`${plain(COST[0])}.*?${plain(COST[1])}`),
  new RegExp(`(All of them are|It is|[\\d,]+ of them (is|are))${plain(FAKE)}`),
  new RegExp(plain(NOT_YET)),
];

/**
 * The reply without what the page itself keeps on show: the cost, warnings, whether the agents
 * are fake, why the draft cannot start, and the company if it is still the same. Without a
 * company the page shows none of this, so then the reply stays whole.
 */
export function replyOf(answer: ChatAnswer, companyShown: boolean): string {
  const { reply, event, estimate, reason } = answer;
  if (!event) return reply;
  let rest = [...estimate.warnings, reason ?? ""].reduce((text, said) => text.replace(said, ""), reply);
  for (const said of SAID_BY_PAGE) rest = rest.replace(said, "");
  if (companyShown) {
    rest = rest.replace(new RegExp(`${plain(ABOUT)}.*? is expected on [\\d-]+\\.`), "");
  }
  return rest.replace(/ {2,}/g, " ").trim() || reply;
}
