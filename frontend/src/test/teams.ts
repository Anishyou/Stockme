import type { IdeaTest, Lineup, MadeFrom, OtherVersion } from "../api/types";
import { TOO_LITTLE } from "./labSamples";

/** Samples for a team with an instruction of the owner */
export const madeFrom = (change: Partial<MadeFrom> = {}): MadeFrom => ({
  lineup_id: 12,
  lineup_name: "One analyst and a judge",
  instructions: [{ agent: "judge", text: "Name the <b>one-off</b> effects." }],
  expected_effect: "Fewer surprises.",
  look_back_id: 1,
  saved_at: "2027-01-05T10:00:00Z",
  ...change,
});

const TEAM: Lineup = {
  id: 12,
  name: "One analyst and a judge",
  created_at: "2027-01-01T00:00:00Z",
  agents: [
    { position: 1, role: "news", model: "fake:steady" },
    { position: 2, role: "judge", model: "fake:steady" },
  ],
  made_from: null,
  dropped: false,
};

/** Team 12, and team 13 that was made from it */
export const TEAMS: [Lineup, Lineup] = [
  TEAM,
  { ...TEAM, id: 13, name: `${TEAM.name}, with an instruction`, made_from: madeFrom() },
];

export const other = (change: Partial<OtherVersion> = {}): OtherVersion => ({
  lineup_id: 13,
  lineup_name: TEAMS[1].name,
  made_from: madeFrom(),
  run_id: null,
  estimate: {
    estimated_usd: "0.31000000",
    at_most_usd: "0.98100000",
    budget_usd: "2.00",
    warnings: [],
    assumptions: [],
  },
  can_start: true,
  reason: null,
  ...change,
});

export const ideaTest = (change: Partial<IdeaTest> = {}): IdeaTest => ({
  lineup_id: 13,
  lineup_name: TEAMS[1].name,
  made_from: madeFrom(),
  made_up: false,
  decision: "open",
  decided_at: null,
  starts_by_itself: false,
  waiting: 0,
  left_out: [],
  comparison: TOO_LITTLE,
  further_results: { more: 21, note: "At least" },
  ...change,
});
