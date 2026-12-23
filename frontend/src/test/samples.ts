import type { components } from "../api/schema";
import type { EarningsEvent, Role } from "../api/types";

type RunAnswer = components["schemas"]["RunOut"];

export const EVENT: EarningsEvent = {
  id: 7,
  company: {
    id: 1,
    name: "Example AG",
    ticker: "EXA",
    country: "DE",
    isin: null,
    home_index: "DAX",
  },
  period: "2027-Q1",
  report_at: "2027-04-22T07:00:00+02:00",
  eps_estimate: "1.4500",
  eps_basis: "ifrs",
  currency: "EUR",
};

const LINEUP: [Role, string][] = [
  ["filings", "fake:steady"],
  ["news", "fake:steady"],
  ["numbers", "fake:steady"],
  ["bull", "fake:steady"],
  ["bear", "fake:steady"],
  ["judge", "fake:one"],
  ["judge", "fake:two"],
  ["judge", "fake:three"],
];

/** As the API sends it, statement included. */
export function sampleRun(change: Partial<RunAnswer> = {}): RunAnswer {
  return {
    id: 3,
    event_id: EVENT.id,
    lineup_id: 1,
    status: "running",
    error: null,
    started_at: "2027-04-01T10:00:00Z",
    finished_at: null,
    budget_usd: "2.00000000",
    spent_usd: "0.12345678",
    reserved_usd: "0.00000000",
    documents: [
      {
        name: "D1",
        title: "Quarterly statement",
        url: "https://example.com/q4",
        published_at: "2027-01-30T08:00:00Z",
      },
      {
        name: "D2",
        title: "Odd link",
        url: "javascript:alert(1)",
        published_at: "2027-01-31T08:00:00Z",
      },
    ],
    agents: LINEUP.map(([role, model], i) => ({
      position: i + 1,
      role,
      model,
      state: "waiting",
      claims: [],
      claims_dropped: 0,
      reason: null,
      calls: 0,
      cost_usd: "0.00000000",
    })),
    forecasts: [],
    ...change,
  };
}

const forecast = (
  question: "eps_beat" | "beats_index",
  median: string,
  answers: string[],
): RunAnswer["forecasts"][number] => ({
  question,
  median,
  geometric_mean: median,
  mean: median,
  eps_estimate: "1.4500",
  eps_basis: "ifrs",
  currency: "EUR",
  report_at: EVENT.report_at,
  locked_at: "2027-04-01T10:05:00Z",
  locked_in_time: true,
  votes: answers.map((probability, i) => ({
    agent: 6 + i,
    yes: probability,
    no: "0.3",
    probability,
  })),
  statement: '{"salt":"do-not-show-this"}',
  digest: "abc",
});

export function lockedRun(): RunAnswer {
  const run = sampleRun();
  return {
    ...run,
    status: "done",
    finished_at: "2027-04-01T10:05:00Z",
    agents: run.agents.map((agent) => ({
      ...agent,
      state: "done",
      calls: 1,
      ...(agent.role === "judge"
        ? { reason: `Reason of ${agent.model}` }
        : { claims: [{ text: `<b>Claim</b> of ${agent.role}`, document: "D1" }] }),
    })),
    forecasts: [
      forecast("eps_beat", "0.69", ["0.58", "0.72", "0.69"]),
      forecast("beats_index", "0.55", ["0.5", "0.55", "0.6"]),
    ],
  };
}
