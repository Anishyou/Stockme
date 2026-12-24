import { addResult, listResults } from "../api/reports";
import { ApiError } from "../api/request";
import type { NewResult, Result } from "../api/types";
import { minus } from "../lib/decimal";
import { webAddress } from "../lib/webAddress";
import { newest } from "./results";

const same = (a: string | null, b: string | number) =>
  a !== null && !/[1-9]/.test(minus(a, String(b)) ?? "1");

/** Whether a stored result says the same as one that was typed. The reason does not matter. */
export function saysTheSame(stored: Result, typed: NewResult): boolean {
  if (stored.question !== typed.question) return false;
  // The API may write the same address in another way than this browser.
  if ((webAddress(stored.source_url) ?? stored.source_url) !== typed.source_url) return false;
  return typed.question === "eps_beat"
    ? same(stored.reported_eps, typed.reported_eps) &&
        stored.eps_basis === typed.eps_basis &&
        stored.currency === typed.currency
    : same(stored.share_change_pct, typed.share_change_pct) &&
        same(stored.index_change_pct, typed.index_change_pct);
}

export type Stored =
  | { is: "stored" }
  /** It is in the history already, so nothing was sent now. */
  | { is: "there" }
  | { is: "missing" }
  /** The answer got lost, and nobody could say whether the result is there. */
  | { is: "unclear" }
  /** Somebody else has recorded another one, which counts now. */
  | { is: "overtaken"; by: Result };

/** What the history says about a result that was sent. */
export async function lookFor(event: number, typed: NewResult): Promise<Stored> {
  const results = await listResults(event).catch(() => null);
  if (!results) return { is: "unclear" };
  const later = results.filter((result) => result.number > (typed.corrects ?? 0));
  if (later.some((result) => saysTheSame(result, typed))) return { is: "there" };
  const by = newest(later, typed.question);
  return by ? { is: "overtaken", by } : { is: "missing" };
}

/**
 * Stores a result. The API takes a first result once, and a correction only of the newest
 * one, so it can never store the same thing twice. After a lost answer or such a refusal the
 * history says what became of it, and a lost one is looked for again before the next try.
 */
export async function store(event: number, typed: NewResult, lostBefore: boolean): Promise<Stored> {
  if (lostBefore) {
    const found = await lookFor(event, typed);
    if (found.is !== "missing") return found;
  }
  try {
    await addResult(event, typed);
    return { is: "stored" };
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (error.lost) return lookFor(event, typed);
    const found = error.status === 409 ? await lookFor(event, typed) : null;
    // Other refusals, such as a report time that has not passed yet, speak for themselves.
    if (!found || found.is === "missing" || found.is === "unclear") throw error;
    return found;
  }
}
