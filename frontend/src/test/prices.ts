import type {
  AskedClose,
  EventRun,
  Forecast,
  Market,
  MarketQuestion,
  PriceQuestion,
  PriceResult,
} from "../api/types";
import { US, listed, source } from "./reports";
import { PRICE, lockedRun, sampleRun } from "./samples";

/** Samples for price questions. The dates are far away, so that no test depends on today. */
export const QUESTION: PriceQuestion = {
  id: 12,
  day: "2099-01-26",
  level: "418.6300",
  level_kind: "last_close",
  last_close: "418.6300",
  last_close_day: "2098-12-23",
  currency: "USD",
  horizon: "month",
  lock_before: "2098-12-29T14:30:00Z",
  closes_at: "2099-01-26T21:00:00Z",
  created_at: "2098-12-24T09:00:00Z",
  company: US,
  state: "locked",
};

/** The same with its day long past */
export const OVER: PriceQuestion = {
  ...QUESTION,
  day: "2020-01-27",
  last_close_day: "2019-12-23",
  lock_before: "2019-12-30T14:30:00Z",
  closes_at: "2020-01-27T21:00:00Z",
  state: "result_recorded",
};

export const priceQuestion = (change: Partial<PriceQuestion> = {}): PriceQuestion => ({
  ...QUESTION,
  ...change,
});

export const priceRunning = (question = QUESTION) => ({
  ...sampleRun(),
  kind: "price" as const,
  event_id: question.id,
  price_question: question as AskedClose,
});

/** With the one forecast that such a run has: 69% from three judges */
export function priceRun({
  question = QUESTION,
  market,
  scoring,
  median = "0.690000",
}: {
  question?: PriceQuestion;
  market?: Partial<Market>;
  scoring?: Forecast["scoring"];
  median?: string;
} = {}) {
  const run = lockedRun(market);
  const forecasts = run.forecasts.slice(0, 1).map((forecast) => ({
    ...forecast,
    question: "closes_above" as const,
    median,
    eps_estimate: null,
    eps_basis: null,
    currency: question.currency,
    report_at: question.lock_before,
    index_name: null,
    scoring: scoring ?? forecast.scoring,
  }));
  return { ...run, ...priceRunning(question), status: run.status, forecasts, agents: run.agents };
}

export const MARKET: Partial<Market> = {
  ...PRICE,
  price: "0.570",
  url: "https://polymarket.com/event/smp",
  question: "Will Sample (SMP) close above $418.63?",
};

export const priceListed = (change: Partial<EventRun> = {}) =>
  listed({ counts_for: ["closes_above"], ...change });

export const priceResult = (change: Partial<PriceResult> = {}): PriceResult => ({
  id: 1,
  question_id: 12,
  number: 1,
  close: "430.0000",
  shares: "1.0000000000",
  currency: "USD",
  source: "eodhd-prices",
  reason: null,
  recorded_at: "2020-01-28T08:00:00Z",
  ...change,
});

export const marketQuestion = (change: Partial<MarketQuestion> = {}): MarketQuestion => ({
  day: "2099-01-26",
  level: "420.0000",
  horizon: "month",
  can_ask: true,
  reason: null,
  traded: true,
  question_id: null,
  ...change,
});

export const PRICES_ON = source({ name: "eodhd-prices", usable: true, problem: null, countries: ["US", "DE"] });
export const PRICES_OFF = source({
  name: "eodhd-prices",
  problem: "Set EODHD_API_KEY to use this source",
  countries: ["US", "DE"],
});
