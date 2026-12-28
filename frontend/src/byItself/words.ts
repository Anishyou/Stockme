import type { ByItselfCost, DiaryEntry, Lineup, NotStarted, Planned, SubjectKind } from "../api/types";
import { usd } from "../lib/decimal";
import { modelName, withModelNames } from "../lib/models";
import { capital, count, list, sentence } from "../lib/words";
import { keysIn } from "../connect/HowTo";
import { reportLink } from "../reports/address";
import { runLink, shareLink } from "../run/address";
import { isFake, modelsOf } from "../run/lineup";

type Untried = "moved" | "not_running" | "added_late";
type Met = Exclude<NotStarted, Untried | "other">;

/** What was in the way of a try: while it waits, and as it was at the last try */
const MET: Record<Met, [now: string, then: string]> = {
  no_estimate: [
    "There is no estimate of the analysts to compare with.",
    "there was no estimate of the analysts to compare with.",
  ],
  nothing_to_read: [
    "There is nothing recent to read about this company.",
    "there was nothing recent to read about this company.",
  ],
  no_close: [
    "The closing price of the last trading day is not known yet.",
    "the closing price of the last trading day was not known.",
  ],
  no_key: ["The key for one of the models is missing.", "the key for one of the models was missing."],
  no_budget: ["There is no monthly budget.", "there was no monthly budget."],
  budget_too_low: [
    "There is no room for it in the monthly budget.",
    "there was no room for it in the monthly budget.",
  ],
  dearer: ["A run can cost more than you agreed to.", "a run could cost more than you had agreed to."],
  no_price: [
    "What a run costs is not known, or it is more than one run may spend.",
    "what a run costs was not known, or it was more than one run may spend.",
  ],
  reported: ["The source says that the report is out already.", "the source said that the report was out already."],
};

const UNTRIED: Record<Untried, string> = {
  moved: "The report was moved to an earlier time, which left no time to start.",
  not_running: "The app was off, or busy with others until it was too late.",
  added_late: "The report only became known when it was too late.",
};

/** Whose key is missing, if the service names it */
function met(reason: Met, text: string | null): [now: string, then: string] {
  const makers = keysIn(text ?? "").map((topic) => (topic === "anthropic" ? "Claude" : "OpenRouter"));
  if (reason !== "no_key" || makers.length === 0) return MET[reason];
  const [what, is, was] = makers.length > 1 ? ["keys", "are", "were"] : ["key", "is", "was"];
  const whose = `he ${what} for ${list(makers)}`;
  return [`T${whose} ${is} missing.`, `t${whose} ${was} missing.`];
}

const isMet = (reason: string): reason is Met => reason in MET;
const fromService = (text: string | null) => capital(sentence(withModelNames(text ?? "Something went wrong")));

/** Why something waits */
export function waitingText(reason: NotStarted, text: string | null): string {
  if (isMet(reason)) return met(reason, text)[0];
  return reason === "other" ? fromService(text) : UNTRIED[reason];
}

/** Why something was missed. Nobody knows whether what it met last was still so at the end. */
export function missedText(reason: NotStarted, text: string | null): string {
  if (isMet(reason)) return `When it was last tried, ${met(reason, text)[1]}`;
  return reason === "other" ? `When it was last tried: ${fromService(text)}` : UNTRIED[reason];
}

/** Why the switch cannot go on */
export function refusalText({ code, text }: NonNullable<ByItselfCost["refusal"]>): string {
  if (!isMet(code)) return `It cannot be switched on yet. ${fromService(text)}`;
  const [now] = met(code, text);
  return `It cannot be switched on yet: ${now.charAt(0).toLowerCase()}${now.slice(1)}`;
}

/** Only the owner can do something about these. The others can still come in by themselves. */
const NEEDS_OWNER: NotStarted[] = ["dearer", "no_budget", "budget_too_low", "no_key", "no_price"];

export const needsOwner = ({ in_the_way: way }: Planned) => way !== null && NEEDS_OWNER.includes(way.reason);

/** Where what is missing can be added, or the run started by hand. Without a reason it is too late
 * to add anything. */
export function wayOut(
  kind: SubjectKind,
  reason: NotStarted | null,
  { company_id: company, subject_id: subject }: Planned | DiaryEntry,
): { text: string; href: string } {
  if (kind === "price" || subject === null) {
    return { text: reason === "no_close" ? "Get the closing price" : "Ask it yourself", href: shareLink(company) };
  }
  if (reason === "no_estimate") return { text: "Add the estimate", href: reportLink(subject) };
  if (reason === "nothing_to_read") return { text: "Add something to read and start it yourself", href: runLink(kind, subject) };
  return { text: "See the report", href: reportLink(subject) };
}

/** The number tells teams apart, as two can have the same agents. Few names say what is in them. */
export function teamName({ id, name, agents }: Lineup): string {
  const models = modelsOf(agents);
  const [first = ""] = models;
  const who = models.every(isFake)
    ? "test models"
    : models.length > 1
      ? `${modelName(first)} and ${count(models.length - 1, "other")}`
      : modelName(first);
  return `Team ${id}: ${name}, ${who}`;
}

export const aboutUsd = (amount: string) => {
  const text = usd(amount);
  return text.startsWith("$") ? `about ${text}` : text;
};
