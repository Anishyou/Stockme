import type { AskedClose, EarningsEvent, Forecast, Question } from "../api/types";
import { showMoment } from "../lib/dates";
import { percent, perShare } from "../lib/decimal";

/** The words for what is asked, which several screens share. */

/** "$420.00", the price to beat */
export const levelOf = ({ level, currency }: Pick<AskedClose, "level" | "currency">) =>
  perShare(level, currency);

/** The question about a report. A forecast stands for the estimate that it was asked about. */
export function askAbout(
  company: EarningsEvent["company"],
  { eps_estimate, currency }: Pick<EarningsEvent, "eps_estimate" | "currency">,
): string {
  return eps_estimate
    ? `Will ${company.name} beat the estimate of ${perShare(eps_estimate, currency)}?`
    : `Will ${company.name} beat the ${company.home_index} in the first session after its report?`;
}

/** "The report for 2027-Q1 comes on 22 Apr 2027, 07:00." */
export function reportOf(event: EarningsEvent, past: boolean, report_at = event.report_at): string {
  const comes = past ? "came" : event.report_at_follows_source ? "is expected" : "comes";
  return `The report for ${event.period} ${comes} on ${showMoment(report_at)}.`;
}

/**
 * What a chance is about. It belongs right after the number, so that nobody has to guess whether
 * 41% is good: "41% chance of a beat".
 */
export function chanceOf(question: Question, index: string, asked: AskedClose | null): string {
  if (question === "eps_beat") return "chance of a beat";
  if (question === "beats_index") return `chance of beating the ${index}`;
  return `chance of closing above ${asked ? levelOf(asked) : "the level"}`;
}

/** Which way a chance points. In the middle, nobody should read a side. */
export type Side = "yes" | "no" | "either";

export function sideOf(chance: string): Side {
  const whole = percent(chance);
  return whole > 55 ? "yes" : whole < 45 ? "no" : "either";
}

/** The call in words, for every page: "SAP will probably not beat the estimate" */
export function callOf(
  company: string,
  { question, median }: Pick<Forecast, "question" | "median">,
  index: string,
  asked: AskedClose | null,
): string {
  const side = sideOf(median);
  if (side === "either") return `${company} could go either way`;
  const deed =
    question === "eps_beat"
      ? "beat the estimate"
      : question === "beats_index"
        ? `beat the ${index}`
        : asked?.level_kind === "last_close"
          ? "go up"
          : `close above ${asked ? levelOf(asked) : "the level"}`;
  return `${company} will probably ${side === "no" ? "not " : ""}${deed}`;
}

/** The same call where a list has no room for a sentence */
export const SIDES: Record<Side, string> = {
  yes: "Probably yes",
  no: "Probably not",
  either: "Could go either way",
};

/** What 0% and 100% stand for on the line of the judges */
export const ENDS: Record<Question, [string, string]> = {
  eps_beat: ["Sure miss", "Sure beat"],
  beats_index: ["Sure to trail", "Sure to lead"],
  closes_above: ["Surely not", "Surely above"],
};
