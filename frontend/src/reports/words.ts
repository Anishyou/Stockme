import type { Call, EpsBasis, Forecast, Result } from "../api/types";
import { chanceText, minus, percent, perShare, round, trimmed } from "../lib/decimal";
import { count } from "../lib/words";

export const BASIS: Record<EpsBasis, string> = {
  adjusted: "adjusted (non-GAAP)",
  gaap: "GAAP",
  ifrs: "IFRS",
};

/** "Will SAP beat?" turned into what we expect. In the middle, nobody should read a side. */
export function expectation(company: string, forecast: Forecast, index: string): string {
  const chance = percent(forecast.median);
  const target = forecast.question === "eps_beat" ? "" : ` the ${index}`;
  if (chance > 55) return `${company} will probably beat${target}`;
  if (chance < 45) return `${company} will probably not beat${target}`;
  return `${company} could go either way`;
}

export function closeness(median: string): string {
  const chance = percent(median);
  if (chance >= 45 && chance <= 55) return "close to a coin flip";
  return chance > 55 ? "more likely than not" : "less likely than not";
}

export const CALL: Record<Call, string> = {
  right: "Right call.",
  wrong: "Wrong call.",
  no_call: "50% takes no side, so this was no call.",
};

type Facts = Pick<Result, "question" | "reported_eps" | "share_change_pct" | "index_change_pct">;

/** How far a result is above what it had to beat. Null if a number is missing. */
function above(result: Facts, estimate: string | null): string | null {
  const [value, toBeat] =
    result.question === "eps_beat"
      ? [result.reported_eps, estimate]
      : [result.share_change_pct, result.index_change_pct];
  return value === null || toBeat === null ? null : minus(value, toBeat);
}

const isZero = (value: string) => !/[1-9]/.test(value);

/** What the company or its share did: "beat", "missed". Never what we did. */
export function deed(result: Facts, estimate: string | null, index: string): string {
  const gap = above(result, estimate);
  if (gap === null) return "has reported";
  if (result.question === "eps_beat") {
    if (isZero(gap)) return "only met the estimate";
    return gap.startsWith("-") ? "missed" : "beat";
  }
  if (isZero(gap)) return `moved exactly like the ${index}`;
  return gap.startsWith("-") ? `fell behind the ${index}` : `beat the ${index}`;
}

/** "7 cents", "€1.20" or "0.5 points", without a sign. Empty if there is no gap. */
export function gapText(result: Facts, estimate: string | null, currency: string): string {
  const gap = above(result, estimate)?.replace("-", "") ?? "0";
  if (isZero(gap)) return "";
  if (result.question === "beats_index") return trimmed(gap) === "1" ? "1 point" : `${trimmed(gap)} points`;
  const cents = /^0\.(\d\d)0*$/.exec(gap)?.[1];
  const hasCents = currency === "USD" || currency === "EUR";
  return cents && hasCents ? count(Number(cents), "cent") : perShare(gap, currency);
}

/** "+3.25%". The sign says which way it went, because colour alone would not. */
export function change(value: string): string {
  const short = trimmed(round(value, 4) ?? value);
  if (short === "0" || short === "-0") return "0%";
  return short.startsWith("-") ? `−${short.slice(1)}%` : `+${short}%`;
}

/** The facts of a result on one line, never a yes or no */
export const factsOf = (result: Result) =>
  result.question === "eps_beat"
    ? `${perShare(result.reported_eps ?? "0", result.currency ?? "")}, ${result.eps_basis ? BASIS[result.eps_basis] : ""}`
    : `Stock ${change(result.share_change_pct ?? "0")}, ${result.index_name ?? "index"} ${change(result.index_change_pct ?? "0")}`;

/** The headline once the report is out. "Missed" is about the company, the call about us. */
export function outcome(
  company: string,
  forecast: Forecast,
  result: Result | null,
  index: string,
): string {
  const said = `We said ${chanceText(forecast.median)}.`;
  const { call, not_scored_because: why } = forecast.scoring ?? NOT_SCORED;
  if (why === "locked_late") return `${said} It does not count.`;
  if (why === "time_disputed") return `${said} It does not count yet.`;
  if (why === "does_not_match") return `${said} The result cannot be compared.`;
  if (!result || !call) return `${said} The result is still missing.`;
  return `${said} ${company} ${deed(result, forecast.eps_estimate, index)}. ${CALL[call]}`;
}

/** Why a forecast is not scored although there is one, if that will not change by itself. */
export function notScored({ scoring, question }: Forecast): string | null {
  switch (scoring?.not_scored_because) {
    case "locked_late":
      return "The report time was later corrected to before the lock, so this forecast is not scored.";
    case "time_disputed":
      return "It locked after an earlier report time that the source now names, so it is not scored until you decide.";
    case "does_not_match":
      return question === "eps_beat"
        ? "The result is on another basis or in another currency than the forecast, so it cannot score it."
        : "The result is about another index than the forecast, so it cannot score it.";
    default:
      return null;
  }
}

/** Only very old runs have no scoring at all. */
const NOT_SCORED = { call: null, not_scored_because: null };
