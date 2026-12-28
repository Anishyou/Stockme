import type { ByItself, ByItselfCost, DiaryEntry, Lineup, Planned } from "../api/types";

/** Samples for forecasts that start by themselves */
export const team = (id: number, model = "openrouter:v/a", name = `Team ${String(id)}`): Lineup => ({
  id,
  name,
  created_at: "2027-01-01T10:00:00Z",
  agents: [
    { role: "news", model, position: 1 },
    { role: "judge", model, position: 1 },
  ],
  made_from: null,
  dropped: false,
});

export const aloneOf = (id: number, model = "openrouter:v/a"): Lineup => ({
  id,
  name: "1 judge",
  created_at: "2027-01-01T10:00:00Z",
  agents: [{ role: "judge", model, position: 1 }],
  made_from: null,
  dropped: false,
});

export const OFF: ByItself = {
  is_on: false,
  team: null,
  one_model: null,
  number: null,
  since: null,
  at_most_usd: null,
  plan: [],
  diary: [],
};

export const on = (change: Partial<ByItself> = {}): ByItself => ({
  ...OFF,
  is_on: true,
  team: team(1),
  number: 1,
  since: "2027-01-05T10:00:00Z",
  at_most_usd: "0.80",
  ...change,
});

export const cost = (change: Partial<ByItselfCost> = {}): ByItselfCost => ({
  usual_usd: "0.31",
  one_model_usual_usd: null,
  at_most_usd: "0.80",
  expected: 3,
  due_now: false,
  week_usual_usd: "0.93",
  week_at_most_usd: "2.40",
  refusal: null,
  ...change,
});

export const planned = (change: Partial<Planned> = {}): Planned => ({
  company_id: 1,
  company: "Example AG",
  subject_id: 7,
  period: "2027-Q1",
  lineup_id: 1,
  one_model: false,
  report_at: "2099-04-22T22:00:00Z",
  opens_at: "2099-04-22T00:00:00Z",
  ends_at: "2099-04-22T20:00:00Z",
  in_the_way: null,
  ...change,
});

export const entry = (change: Partial<DiaryEntry> = {}): DiaryEntry => ({
  company_id: 1,
  company: "Example AG",
  subject_id: 7,
  period: "2027-Q1",
  lineup_id: 1,
  one_model: false,
  at: "2027-01-06T10:00:00Z",
  by_hand: false,
  run_id: 3,
  status: "done",
  team: "Team 1",
  made_up: false,
  missed_because: null,
  text: null,
  try_until: null,
  ...change,
});

export const missed = (change: Partial<DiaryEntry> = {}): DiaryEntry =>
  entry({ run_id: null, status: null, missed_because: "not_running", ...change });
