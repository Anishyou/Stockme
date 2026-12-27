import type { Call, Company, EventRun, Forecast, Question, ReportDetail, Result, Source } from "../api/types";
import { EVENT, lockedRun } from "./samples";

/** Samples for the Report screen. The dates are far away, so that no test depends on today. */
export const AHEAD: ReportDetail = {
  ...EVENT,
  report_at: "2099-04-22T07:00:00+02:00",
  state: "locked",
  made_up: false,
  earlier_report: null,
  time_decision: null,
};
export const OUT: ReportDetail = {
  ...EVENT,
  report_at: "2020-04-22T07:00:00+02:00",
  state: "result_missing",
  made_up: false,
  earlier_report: null,
  time_decision: null,
};
export const US: Company = {
  id: 2,
  name: "Sample Inc",
  ticker: "SMP",
  country: "US",
  isin: null,
  home_index: "S&P 500",
};

type LockedRun = ReturnType<typeof lockedRun>;
export const reportRun = (change: Partial<LockedRun> = {}): LockedRun => ({ ...lockedRun(), ...change });

/** What the API says about a forecast once the results are in */
export const RIGHT = scored("right");
export const WRONG = scored("wrong");
export function scored(call: Call) {
  return { answer: true, call, not_scored_because: null };
}
type Scoring = NonNullable<Forecast["scoring"]>;
export const left = (why: Scoring["not_scored_because"]): Scoring => ({
  answer: null,
  call: null,
  not_scored_because: why,
});

/** The run with what the API says about its two forecasts */
export const scoredRun = (eps: Scoring, index: Scoring = left("result_missing"), run = reportRun()) => ({
  ...run,
  forecasts: run.forecasts.map((f) => ({ ...f, scoring: f.question === "eps_beat" ? eps : index })),
});

/** One of its forecasts, as the pages know it */
export function locked(question: Question): Forecast {
  const found = reportRun().forecasts.find((f) => f.question === question);
  if (!found) throw new Error(question);
  return found;
}

export const listed = (change: Partial<EventRun> = {}): EventRun => ({
  id: 3,
  lineup_id: 1,
  lineup_name: "Three judges",
  made_up: false,
  prompt_version: "1",
  version: "1:1",
  made_from: null,
  by_itself: false,
  locked_at: "2020-04-01T10:05:00Z",
  counts_for: ["eps_beat", "beats_index"],
  status: "done",
  error: null,
  started_at: "2020-04-01T10:00:00Z",
  finished_at: "2020-04-01T10:05:00Z",
  budget_usd: "2.00",
  spent_usd: "0.12",
  ...change,
});

const RESULT: Result = {
  id: 1,
  event_id: EVENT.id,
  question: "eps_beat",
  number: 1,
  reported_eps: "1.5200",
  eps_basis: "ifrs",
  currency: "EUR",
  share_change_pct: null,
  index_change_pct: null,
  index_name: null,
  event_eps_estimate: "1.4500",
  source_url: "https://example.com/q1",
  reason: null,
  recorded_at: "2020-04-22T08:00:00Z",
};

export const epsResult = (change: Partial<Result> = {}): Result => ({ ...RESULT, ...change });

export const indexResult = (change: Partial<Result> = {}): Result => ({
  ...RESULT,
  id: 2,
  question: "beats_index",
  reported_eps: null,
  eps_basis: null,
  currency: null,
  share_change_pct: "-1.2000",
  index_change_pct: "0.4000",
  index_name: "DAX",
  event_eps_estimate: null,
  source_url: "https://example.com/prices",
  ...change,
});

export const source = (change: Partial<Source> = {}): Source => ({
  name: "finnhub-news",
  usable: false,
  problem: "This source is not connected yet",
  daily: false,
  countries: ["US"],
  allowance: null,
  ...change,
});
