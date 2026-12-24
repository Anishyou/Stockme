import { refusedOf } from "../api/prices";
import { messageOf } from "../api/request";
import type {
  Call,
  Company,
  Forecast,
  Horizon,
  PriceQuestion,
  PriceResult,
  PriceState,
  PriceTerms,
  Refusal,
  Refused,
} from "../api/types";
import { showDay, showMoment, showShortDay, showWeekday } from "../lib/dates";
import { chanceText, minus, percent, perShare, times } from "../lib/decimal";
import { placeOf } from "../lib/exchanges";
import { sentence } from "../lib/words";
import { CALL } from "../reports/words";
import { levelOf } from "../run/question";

/** How `minus` writes that there is no difference */
const NONE = minus("1", "1") ?? "0";

export const HORIZONS: Record<Horizon, string> = {
  week: "About a week",
  month: "About a month",
  quarter: "About three months",
};

/** A question, stored or not yet */
export type Asked = PriceTerms & { company: Company };

/** "in New York", "on Xetra" */
const atHome = ({ company: { country } }: Asked) =>
  `${country === "US" ? "in" : "on"} ${placeOf(country)}`;

export const ask = (question: Asked) =>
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

/** The figures that make up a question, besides the price to beat */
export function factsOf(question: Asked) {
  const { day, horizon, last_close, last_close_day, currency, lock_before } = question;
  return {
    day: ["Day", showWeekday(day), `${HORIZONS[horizon]} ahead`],
    lastClose: ["Last close", perShare(last_close, currency), `On ${showDay(last_close_day)}`],
    lock: ["Lock before", showMoment(lock_before), "Later, a forecast would already know too much"],
  } as const;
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

const VERDICTS: Record<Call, string> = { right: "Right", wrong: "Wrong", no_call: "No call" };

/** What came of a question whose result is there, in a word or two */
export function verdict({ forecast, result }: Pick<PriceQuestion, "forecast" | "result">): string {
  if (!forecast) return "No forecast";
  if (forecast.call) return VERDICTS[forecast.call];
  return result?.answer === null ? "Closed in another currency" : "Not scored";
}

/** The close as the level counts it, so that both can be compared */
export const closeOf = (result: Pick<PriceResult, "close" | "shares" | "currency">) =>
  `${perShare(counted(result), result.currency)}${wasSplit(result) ? ", counted without the split" : ""}`;

export interface Problem {
  text: string;
  /** Fresh closing prices would help */
  needsPrices?: boolean;
  /** The number of the same question, which was asked before */
  same?: number | null;
}

/** What is known beside the fixed word. The list of Polymarket has nothing more. */
type Known = Partial<Omit<Refused, "detail" | "code">>;

const nothingStored = (company: string): Problem => ({
  text: `No closing price of ${company} is stored yet, so there is nothing to start from.`,
  needsPrices: true,
});

const REFUSALS: Record<Refusal, (company: string, known: Known) => Problem> = {
  no_company: (company) => ({ text: `${company} is not in the app any more. Load this page again.` }),
  no_source: nothingStored,
  no_close: nothingStored,
  close_too_old: (company, { last_close_day: day }) => ({
    text: `The newest closing price of ${company} is ${day ? `from ${showDay(day)}. That is ` : ""}too old: it has to be from one of the last two trading days.`,
    needsPrices: true,
  }),
  other_currency: (company, { currency }) => ({
    text: `The last close of ${company} is stored in ${currency ?? "another currency"}, but its exchange does not trade in that. So nothing can be compared with it.`,
  }),
  outside_calendar: () => ({
    text: "The trading days are not known that far ahead, so the exact day cannot be told. Choose something nearer.",
  }),
  no_trading_day: () => ({ text: "The exchange does not trade on this day, or the day has passed." }),
  too_near: () => ({ text: "This day is too near. A few trading days have to be left for the forecast." }),
  too_far: () => ({ text: "This day is too far ahead. About three months is the limit." }),
  level_too_far: (_, { last_close, last_close_day, currency }) => ({
    text: `This price is more than ten times above or below the last close${
      last_close && last_close_day && currency
        ? `, which was ${perShare(last_close, currency)} on ${showDay(last_close_day)}`
        : ""
    }. Is the decimal point in the right place?`,
  }),
  asked_already: (_, { question_id: same = null }) => ({
    text: "This question has been asked already.",
    same,
  }),
  terms_changed: () => ({
    text: "The question has changed since you looked: a new closing price came in, or time has passed. Nothing was stored. This is how it stands now. Look at it once more before you ask.",
  }),
  deadline_passed: () => ({
    text: "It has just become too late to lock a forecast for this question, so nothing was stored. It takes a newer closing price.",
    needsPrices: true,
  }),
};

/** A refusal in plain words. Null for a word that this page does not know. */
export function explain(code: Refusal | null, company: string, known: Known = {}): Problem | null {
  return code && Object.hasOwn(REFUSALS, code) ? REFUSALS[code](company, known) : null;
}

/** Why a question could not be looked up or asked */
export function problemOf(error: unknown, company: string): Problem {
  const refused = refusedOf(error);
  const known = refused && explain(refused.code, company, refused);
  return known ?? { text: sentence(messageOf(error)) };
}
