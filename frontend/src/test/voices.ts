import type { WhoSaysWhat } from "../api/types";

type Change = {
  [Voice in "agents" | "polymarket" | "one_model"]?: Partial<WhoSaysWhat[Voice]>;
} & Partial<Omit<WhoSaysWhat, "agents" | "polymarket" | "one_model">>;

/** Our agents with the 69% of the sample runs, and nobody else yet */
export function voices({ agents, polymarket, one_model, ...change }: Change = {}): WhoSaysWhat {
  return {
    question: "closes_above",
    made_up: false,
    answer: null,
    closest: [],
    text: "There is nobody to compare the agents with yet.",
    ...change,
    agents: {
      chance: "0.690000",
      counts: true,
      note: null,
      off_by: null,
      run_id: 3,
      version: "1:1",
      locked_at: "2027-04-01T10:05:00Z",
      versions: 1,
      ...agents,
    },
    polymarket: {
      chance: null,
      counts: false,
      note: "Polymarket had no market for this question.",
      off_by: null,
      market: null,
      ...polymarket,
    },
    one_model: {
      chance: null,
      counts: false,
      note: "No model has answered this alone. It can still be asked.",
      off_by: null,
      status: "none",
      model: null,
      run_id: null,
      version: null,
      locked_at: null,
      can_ask: true,
      would_count: true,
      others: 0,
      answered: [],
      ...one_model,
    },
  };
}

/** Nobody has locked anything yet. */
export const SILENT = voices({
  agents: { chance: null, counts: false, note: "No team of agents has locked a forecast yet.", version: null, run_id: null },
  text: "Nobody has locked a forecast yet.",
});

/** All three have answered. */
export const THREE = voices({
  text: "The agents are 12 points more confident than Polymarket. On 26 Jan we see who was closer.",
  polymarket: { chance: "0.570000", counts: true, note: null },
  one_model: {
    chance: "0.610000",
    counts: true,
    note: null,
    status: "locked",
    model: "openrouter:vendor/clever",
    version: "9:p1",
    run_id: 9,
    can_ask: false,
    would_count: false,
    answered: ["openrouter:vendor/clever"],
  },
});
