import { ApiError } from "../api/request";
import type { Forecast, Horizon, PriceQuestion, PriceResult, PriceState } from "../api/types";
import { showDay, showMoment, showShortDay, showWeekday } from "../lib/dates";
import { chanceText, minus, percent, perShare, times } from "../lib/decimal";
import { placeOf } from "../lib/exchanges";
import { count, sentence } from "../lib/words";
import { CALL } from "../reports/words";
import { levelOf } from "../run/question";

/** How `minus` writes that there is no difference */
const NONE = minus("1", "1") ?? "0";

export const HORIZONS: Record<Horizon, string> = {
  week: "About a week",
  month: "About a month",
  quarter: "About three months",
};

/** "in New York", "on Xetra" */
const atHome = ({ company: { country } }: PriceQuestion) =>
  `${country === "US" ? "in" : "on"} ${placeOf(country)}`;

export const ask = (question: PriceQuestion) =>
  `Will ${question.company.name} close above ${levelOf(question)}?`;

/** The day, where the price to beat comes from, and until when a forecast can lock */
export function about(question: PriceQuestion, late: boolean): string {
  const { day, level_kind, last_close, last_close_day, currency, lock_before } = question;
  const close = perShare(last_close, currency);
  const from =
    level_kind === "last_close"
      ? `${close} was the last close, on ${showDay(last_close_day)}, so the question is whether the share goes up.`
      : `The last close was ${close}, on ${showDay(last_close_day)}.`;
  const until = `A forecast ${late ? "had" : "has"} to lock before ${showMoment(lock_before)}.`;
  return `On ${showWeekday(day)}, ${atHome(question)}. ${from} ${until}`;
}

/** What we expect. In the middle, nobody should read a side. */
export function expectation(question: PriceQuestion, forecast: Forecast): string {
  const { name } = question.company;
  const chance = percent(forecast.median);
  if (chance > 55) return `${name} will probably close above ${levelOf(question)}`;
  if (chance < 45) return `${name} will probably not close above ${levelOf(question)}`;
  return `${name} could go either way`;
}

/** A close in the shares that the level counts in: after two for one, it is doubled. */
export const counted = ({ close, shares }: Pick<PriceResult, "close" | "shares">) =>
  times(close, shares) ?? close;

export const wasSplit = ({ shares }: Pick<PriceResult, "shares">) => minus(shares, "1") !== NONE;

/** Amounts in two currencies say nothing about each other. */
const isElsewhere = (question: PriceQuestion, result: PriceResult) => result.currency !== question.currency;

/** What the share did, never what we did. Exactly the level is not above it. */
export function deed(question: PriceQuestion, result: PriceResult): string {
  if (isElsewhere(question, result)) {
    return `closed at ${perShare(result.close, result.currency)}, which is in another currency than the question`;
  }
  const gap = minus(counted(result), question.level) ?? NONE;
  if (gap === NONE) return `closed at exactly ${levelOf(question)}, which is not above it`;
  return `closed ${gap.startsWith("-") ? "below" : "above"} ${levelOf(question)}`;
}

/** "$11.20", how far the close was from the level. Empty if there is no gap, or none to tell. */
export function gapText(question: PriceQuestion, result: PriceResult): string {
  if (isElsewhere(question, result)) return "";
  const gap = minus(counted(result), question.level);
  return gap === null || gap === NONE ? "" : perShare(gap.replace("-", ""), question.currency);
}

/** The headline once the close is known. Right or wrong is what the API says about us. */
export function outcome(question: PriceQuestion, forecast: Forecast, result: PriceResult): string {
  const call = forecast.scoring?.call;
  const said = `We said ${chanceText(forecast.median)}. ${question.company.name} ${deed(question, result)}.`;
  return call ? `${said} ${CALL[call]}` : said;
}

/**
 * Where a question stands. The page knows the clock between two answers of the service, so
 * that a deadline does not pass unseen.
 */
export function stateNow(state: PriceState, late: boolean, over: boolean): PriceState {
  if (state === "result_recorded") return state;
  if (over) return "result_missing";
  return late && state !== "locked" ? "too_late" : state;
}

/** The same in words, for the list and the page */
export function standing(state: PriceState, { day }: Pick<PriceQuestion, "day">): string {
  switch (state) {
    case "no_forecast":
      return "No forecast yet";
    case "running":
      return "Agents at work";
    case "locked":
      return `Waits for ${showShortDay(day)}`;
    case "too_late":
      return "Too late for a forecast";
    case "result_missing":
      return "Waits for the closing price";
    case "result_recorded":
      return "Result recorded";
  }
}

export interface Problem {
  text: string;
  /** Fresh closing prices would help */
  needsPrices?: boolean;
  /** The number of the same question, which was asked before */
  same?: number;
}

type Reader = (company: string, parts: string[]) => Problem;

/**
 * The service explains a refusal in a sentence and has no fixed word for it. These are the ones
 * that the page can say better or help with. All others are shown as they come.
 */
const REFUSALS: [RegExp, Reader][] = [
  [
    /^No closing price of|^No source of daily prices/,
    (company) => ({
      text: `No closing price of ${company} is stored yet, so there is nothing to start from.`,
      needsPrices: true,
    }),
  ],
  [
    /^The last known close of .* is from (\d{4}-\d\d-\d\d), which is too old/,
    (company, [day = ""]) => ({
      text: `The newest closing price of ${company} is from ${showDay(day)}. That is too old: it has to be from one of the last two trading days.`,
      needsPrices: true,
    }),
  ],
  [
    /^The deadline of this question has passed/,
    () => ({
      text: "With the newest closing price that is stored, it is already too late to lock a forecast. It takes a newer one.",
      needsPrices: true,
    }),
  ],
  [
    /^The trading days are only known from \S+ to (\d{4}-\d\d-\d\d)/,
    (_, [last = ""]) => ({
      text: `The trading days are only known until ${showDay(last)}, and this question goes beyond that. Choose a nearer day.`,
    }),
  ],
  [
    /^This question has been asked already\. It is number (\d+)/,
    (_, [number]) => ({ text: "This question has been asked already.", same: Number(number) }),
  ],
  [
    /^The level is more than (\d+) times away from the last close, ([\d.]+) ([A-Z]{3}) on (\d{4}-\d\d-\d\d)/,
    (_, [most = "", close = "", currency = "", day = ""]) => ({
      text: `This price is more than ${most} times away from the last close, which was ${perShare(close, currency)} on ${showDay(day)}. Is the decimal point in the right place?`,
    }),
  ],
  [
    /^Between now and the close on \S+, (\d+) trading days begin\. It has to be (\d+) to (\d+)/,
    (_, [ahead = "", least = "", most = ""]) => ({
      text: `This day is too ${Number(ahead) > Number(most) ? "far" : "near"}: ${count(Number(ahead), "trading day")} would begin until then. It has to be ${least} to ${most}.`,
    }),
  ],
];

/** A refusal of the service in plain words */
export function explain(refusal: string, company: string): Problem {
  for (const [form, read] of REFUSALS) {
    const match = form.exec(refusal);
    if (match) return read(company, match.slice(1));
  }
  return { text: sentence(refusal) };
}

/** Why a question could not be asked */
export function problemOf(error: unknown, company: string): Problem {
  if (!(error instanceof ApiError)) return { text: "Something went wrong in this page." };
  if (error.lost) {
    return { text: `${sentence(error.message)} Try it again: no question is stored twice.` };
  }
  return explain(error.message, company);
}
