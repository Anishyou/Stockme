import type { Causes, InCommon, LookBack, LookBackCost, LookBacks, LookBackSwitch, WrongCall } from "../api/types";

/** Samples for looking back after a result */
export const lookBack = (change: Partial<LookBack> = {}): LookBack => ({
  id: 1,
  model: "anthropic:claude-opus-5-6",
  made_up: false,
  by_itself: false,
  status: "done",
  error: null,
  about_earlier_result: false,
  call: "wrong",
  explanation: "A <b>tax refund</b> decided it.",
  cause: "not_knowable",
  cause_text: "It could not be known at the lock",
  points: [
    {
      text: "Sales did rise.",
      source: "C1",
      kind: "claim",
      role: "bull",
      claim: "Sales rise",
      title: "Q4 statement",
      url: "https://example.com/q4",
      published_at: "2020-01-30T09:00:00Z",
    },
    {
      text: "The refund came in April.",
      source: "L1",
      kind: "later",
      role: null,
      claim: null,
      title: "Q1 statement",
      url: "javascript:alert(1)",
      published_at: "2020-04-22T05:00:00Z",
    },
  ],
  points_dropped: 1,
  idea: { change: "Ask about taxes.", agent: "judge", effect: "Fewer surprises.", decision: "undecided" },
  later_documents: 3,
  day_was_over: true,
  cost_usd: "0.31000000",
  cost_known: true,
  started_at: "2020-04-24T10:00:00Z",
  finished_at: "2020-04-24T10:02:00Z",
  ...change,
});

export const RUNNING = lookBack({
  id: 9,
  status: "running",
  finished_at: null,
  explanation: null,
  cause: null,
  cause_text: null,
  points: [],
  points_dropped: 0,
  idea: null,
});

/** For the forecast about the estimate in run 3 */
export const lookBacks = (change: Partial<LookBacks> = {}): LookBacks => ({
  forecast_id: 5,
  run_id: 3,
  question: "eps_beat",
  made_up: false,
  call: "wrong",
  cannot: null,
  running: null,
  newest: null,
  failed: null,
  earlier: [],
  ...change,
});

export const cost = (change: Partial<LookBackCost> = {}): LookBackCost => ({
  usual_usd: "0.24000000",
  at_most_usd: "0.98100000",
  refusal: null,
  ...change,
});

export const OFF: LookBackSwitch = { is_on: false, model: null, since: null, at_most_usd: null, problem: null };

export const wrongCall = (number: number, change: string | null = null): WrongCall => ({
  subject_id: 7,
  run_id: number,
  version: "12:1",
  question: "eps_beat",
  company: "Example AG",
  ticker: "EXA",
  about: "2027-Q1",
  chance: "0.69",
  idea: change
    ? { look_back_id: number, change, agent: "judge", effect: "Fewer surprises.", decision: "undecided", versions: [] }
    : null,
});

export const causes = (calls: WrongCall[], change: Partial<Causes> = {}): Causes => ({
  wrong_calls: calls.length,
  is_enough: calls.length >= 5,
  causes:
    calls.length > 0
      ? [{ cause: "not_knowable", text: "It could not be known at the lock", calls }]
      : [],
  kept: [],
  ...change,
});

export const inCommon = (real: Causes, madeUp: Causes = causes([])): InCommon => ({
  enough: 5,
  real,
  made_up: madeUp,
});
