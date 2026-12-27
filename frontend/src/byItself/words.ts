import type { ByItselfCost, Lineup, NotStarted, SubjectKind } from "../api/types";
import { usd, usdUp } from "../lib/decimal";
import { modelName, withModelNames } from "../lib/models";
import { count, sentence } from "../lib/words";
import { isFake, modelsOf } from "../run/lineup";

/** Why nothing started, as it reads both while it waits and once it was missed */
const REASONS: Record<Exclude<NotStarted, "other">, string> = {
  no_estimate: "There is no estimate of the analysts to compare with.",
  nothing_to_read: "There is nothing recent to read about this company.",
  no_close: "No recent closing price is known.",
  no_key: "The key for one of the models is missing.",
  no_budget: "There is no monthly budget.",
  budget_too_low: "There is no room for it in the monthly budget.",
  dearer: "A run can cost more than you agreed to.",
  no_price: "What a run costs is not known, or it is more than one run may spend.",
  reported: "The source says that the report is out already.",
  moved: "The report was moved to an earlier time, which left no time to start.",
  not_running: "The app was off, or busy with others until it was too late.",
  added_late: "The report only became known when it was too late.",
};

export const reasonText = (reason: NotStarted, text: string | null) =>
  reason === "other" ? sentence(withModelNames(text ?? "Something went wrong")) : REASONS[reason];

/** Few names tell teams apart, so the models stand behind them. */
export function teamName({ name, agents }: Lineup): string {
  const models = modelsOf(agents);
  const [first = ""] = models;
  const who = models.every(isFake)
    ? "test models"
    : models.length > 1
      ? `${modelName(first)} and ${count(models.length - 1, "other")}`
      : modelName(first);
  return `${name}, ${who}`;
}

const aboutUsd = (amount: string) => {
  const text = usd(amount);
  return text.startsWith("$") ? `about ${text}` : text;
};

/** What each run costs. A fake team is free, and says what that is worth. */
export function costText(cost: ByItselfCost, isTest: boolean): string {
  if (isTest) return "Free, because these test agents make their answers up.";
  const { usual_usd: usual, one_model_usual_usd: alone, at_most_usd: most } = cost;
  if (usual === null || most === null) return "";
  const more = alone === null ? "" : `, and one model alone ${aboutUsd(alone)} more`;
  return `One run usually costs ${aboutUsd(usual)}${more}. No run costs more than ${usdUp(most)}: that is what you agree to.`;
}

const WHAT: Record<SubjectKind, string> = { earnings: "report", price: "price question" };

/** What the next seven days would bring, and what that makes */
export function weekText(kind: SubjectKind, cost: ByItselfCost, isTest: boolean): string {
  const { expected, week_usual_usd: usual, week_at_most_usd: most } = cost;
  if (expected === 0) return `In the next 7 days, no ${WHAT[kind]} is expected.`;
  const what = `In the next 7 days, ${count(expected, WHAT[kind])} ${expected === 1 ? "is" : "are"} expected`;
  if (isTest || usual === null || most === null) return `${what}.`;
  return `${what}. Together that is usually ${aboutUsd(usual)}, and at most ${usdUp(most)}.`;
}
