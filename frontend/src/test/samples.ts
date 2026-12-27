import type { components } from "../api/schema";
import type { EarningsEvent, Market, Role } from "../api/types";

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
  report_at_follows_source: false,
  eps_estimate_follows_source: false,
};

const NOT_ASKED: Market = {
  status: "not_asked",
  price: null,
  bid: null,
  ask: null,
  volume: null,
  liquidity: null,
  thin: null,
  url: null,
  question: null,
  eps: null,
  eps_basis: null,
  fetched_at: null,
};

/** A price that means something */
export const PRICE: Partial<Market> = {
  status: "saved",
  price: "0.615",
  thin: false,
  url: "https://polymarket.com/event/exa",
  question: "Will Example (EXA) beat quarterly earnings?",
  fetched_at: "2027-04-01T10:05:01Z",
};

const LINEUP: [Role, string][] = [
  ["filings", "fake:steady"],
  ["news", "fake:steady"],
  ["numbers", "fake:steady"],
  ["changes", "fake:steady"],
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
    kind: "earnings",
    lineup_id: 1,
    version: "1:1",
    made_from: null,
    prompt_version: "1",
    by_itself: false,
    status: "running",
    error: null,
    started_at: "2027-04-01T10:00:00Z",
    finished_at: null,
    budget_usd: "2.00000000",
    spent_usd: "0.12345678",
    reserved_usd: "0.00000000",
    left_out: [],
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
  // Never the same as the median, so that nobody mixes them up
  geometric_mean: "0.11",
  mean: "0.12",
  eps_estimate: "1.4500",
  eps_basis: "ifrs",
  currency: "EUR",
  report_at: EVENT.report_at,
  locked_at: "2027-04-01T10:05:00Z",
  locked_in_time: true,
  votes: answers.map((probability, i) => ({
    agent: 7 + i,
    yes: probability,
    no: "0.3",
    probability,
  })),
  statement: '{"salt":"do-not-show-this"}',
  digest: "abc",
  index_name: "DAX",
  scoring: { answer: null, call: null, not_scored_because: "not_reported_yet" },
});

/** Of the agent that compares two reports: a changed outlook, and a promise that is gone */
export const CHANGES: RunAnswer["agents"][number]["claims"] = [
  {
    text: "It is less sure of its growth.",
    document: "D3",
    change: {
      kind: "outlook",
      direction: "worse",
      before: { text: "We expect revenue to grow by at least 8% this year.", document: "D4" },
      after: { text: "We expect revenue to grow in the high single digits this year.", document: "D3" },
    },
  },
  {
    text: "The plan for a buyback is gone.",
    document: "D4",
    change: {
      kind: "promise",
      direction: "unclear",
      before: { text: "<b>We will</b> buy back shares by June.", document: "D4" },
      after: null,
    },
  },
];

const REPORTS: RunAnswer["documents"] = [
  {
    name: "D3",
    title: "Statement of the fourth quarter",
    url: "https://example.com/q4-statement",
    published_at: "2027-01-28T07:00:00Z",
    report: "newest",
  },
  {
    name: "D4",
    title: "Statement of the third quarter",
    url: "https://example.com/q3-statement",
    published_at: "2026-10-29T07:00:00Z",
    report: "earlier",
  },
];

/** With what the outside market says about EPS, if that is part of the story */
export function lockedRun(market: Partial<Market> = {}): RunAnswer {
  const run = sampleRun();
  return {
    ...run,
    status: "done",
    finished_at: "2027-04-01T10:05:00Z",
    documents: [...run.documents, ...REPORTS],
    agents: run.agents.map((agent) => ({
      ...agent,
      state: "done",
      calls: 1,
      ...(agent.role === "judge"
        ? { reason: `Reason of ${agent.model}` }
        : agent.role === "changes"
          ? { claims: CHANGES }
          : { claims: [{ text: `<b>Claim</b> of ${agent.role}`, document: "D1" }] }),
    })),
    forecasts: [
      { ...forecast("eps_beat", "0.69", ["0.58", "0.72", "0.69"]), market: { ...NOT_ASKED, ...market } },
      forecast("beats_index", "0.55", ["0.5", "0.55", "0.6"]),
    ],
  };
}
