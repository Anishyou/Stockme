import type { Call, Country, EpsBasis, Forecast, Result } from "../api/types";
import { chanceText, minus, perShare, round, trimmed } from "../lib/decimal";
import { count } from "../lib/words";
import { sideOf } from "../run/question";

export const BASIS: Record<EpsBasis, string> = {
  adjusted: "adjusted (non-GAAP)",
  gaap: "GAAP",
  ifrs: "IFRS",
};

/** After "companies from" */
export const FROM: Record<Country, string> = { US: "the United States", DE: "Germany" };

/**
 * What came of a forecast. Whoever could go either way before the result was neither right nor
 * wrong after it, so near the middle it only says how far off it was. The score is the same.
 */
export function callText(call: Call, median: string): string {
  if (sideOf(median) !== "either") return call === "right" ? "Right call." : "Wrong call.";
  const said = chanceText(median).replace("%", "");
  // The call is right if the answer was on the side of the forecast.
  const wasYes = (call === "right") === Number(said) > 50;
  if (call === "no_call") return "Too close to call, right in the middle.";
  return `Too close to call, ${shortOf(wasYes ? trimmed(minus("100", said) ?? said) : said, wasYes)}.`;
}

const CALLS: Record<Call, string> = { right: "Right", wrong: "Wrong", no_call: "No call" };

/** The same in a word or two, for the lists */
export const callWord = (call: Call, median: string) =>
  sideOf(median) === "either" ? "Too close to call" : CALLS[call];

/**
 * How far a chance was from the answer. "38 points away" would sound wrong beside a right call,
 * while nobody is surprised that 62% is short of a sure yes.
 */
export const shortOf = (points: number | string, answer: boolean) =>
  `${points} ${Number(points) === 1 ? "point" : "points"} short of a sure ${answer ? "yes" : "no"}`;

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
  who: string,
): string {
  const said = `${who} said ${chanceText(forecast.median)}.`;
  const { call, not_scored_because: why } = forecast.scoring ?? NOT_SCORED;
  if (why === "locked_late") return `${said} It does not count.`;
  if (why === "time_disputed") return `${said} It does not count yet.`;
  if (why === "does_not_match") return `${said} The result cannot be compared.`;
  if (!result || !call) return `${said} The result is still missing.`;
  return `${said} ${company} ${deed(result, forecast.eps_estimate, index)}. ${callText(call, forecast.median)}`;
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
