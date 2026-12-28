import type {
  Beside,
  BesideAll,
  Calibration,
  Comparison,
  Duel,
  Leaderboard,
  LeaderboardEntry,
  LeftOut,
  Lineup,
  Scoreboard,
  ScoredVersion,
} from "../api/types";

const NOTHING: LeftOut = {
  not_first_run: 0,
  locked_late: 0,
  time_disputed: 0,
  not_reported_yet: 0,
  result_missing: 0,
  does_not_match: 0,
};

export const comparison = (change: Partial<Comparison> = {}): Comparison => ({
  verdict: "no_clear_difference",
  shared_events: 42,
  clusters: 4,
  mean_difference: -0.012,
  interval: { low: -0.04, high: 0.016 },
  no_interval_because: null,
  ...change,
});

export const TOO_LITTLE = comparison({
  verdict: "not_enough_data",
  shared_events: 9,
  interval: null,
  no_interval_because: "Shared events: 9. At least 30 are needed",
});

export function version(
  lineup: number,
  name: string,
  change: Partial<ScoredVersion> & { missing?: number } = {},
): ScoredVersion {
  const { missing = 0, ...rest } = change;
  return {
    version: `${lineup}:1`,
    lineup_id: lineup,
    lineup_name: name,
    prompt_version: "1",
    one_model: null,
    made_from: null,
    events: 42,
    left_out: { ...NOTHING, result_missing: missing },
    runs: 45,
    cost_usd: "3.10000000",
    mean_brier: { median: 0.181, geometric_mean: 0.183, mean: 0.185 },
    base_rate: { mean_brier: 0.205, comparison: comparison({ mean_difference: -0.024 }) },
    ...rest,
  };
}

export const UNSCORED = { events: 0, mean_brier: null, base_rate: null };

export const scoreboard = (...versions: ScoredVersion[]): Scoreboard => ({
  question: "eps_beat",
  events_with_result: 42,
  versions,
});

export const duel = (first: ScoredVersion, second: ScoredVersion, change: Partial<Duel> = {}): Duel => ({
  question: "eps_beat",
  first,
  second,
  different_estimates: 0,
  comparison: comparison(),
  further_results: { more: 140, note: "Estimate for a true difference of 0.012" },
  ...change,
});

export const line = (who: Beside["who"], change: Partial<Beside> = {}): Beside => ({
  who,
  other: null,
  mean_errors: { version: 0.181, other: 0.205 },
  comparison: comparison({ mean_difference: -0.024 }),
  further_results: { more: 140, note: "Estimate for a true difference of 0.024" },
  left_out: [],
  ...change,
});

/** A version beside the others. Without any, it stands beside the base rate and Polymarket. */
export const beside = (of: ScoredVersion, ...lines: Beside[]): BesideAll => ({
  question: "eps_beat",
  version: of,
  beside: lines.length > 0 ? lines : [line("base_rate"), line("polymarket")],
});

/** Groups that are not named have no forecasts. */
export const calibration = (
  of: ScoredVersion,
  filled: Record<number, [forecasts: number, said: number, happened: number]>,
): Calibration => ({
  question: "eps_beat",
  version: of,
  groups: Array.from({ length: 10 }, (_, i) => {
    const [forecasts, said, happened] = filled[i] ?? [0, null, null];
    return {
      low: i / 10,
      high: (i + 1) / 10,
      forecasts,
      mean_forecast: said,
      share_of_yes: happened,
    };
  }),
});

export const entry = (model: string, change: Partial<LeaderboardEntry> = {}): LeaderboardEntry => ({
  model,
  rank: 1,
  standing: "tied_with_leader",
  mean_brier: 0.18,
  forecasts: 42,
  behind_leader_by: null,
  interval: null,
  cost_per_event_usd: "0.04000000",
  cost_unclear: 0,
  ...change,
});

export const leaderboard = (entries: LeaderboardEntry[], change: Partial<Leaderboard> = {}): Leaderboard => ({
  question: "eps_beat",
  lineup_id: null,
  different_estimates: 0,
  shared_events: entries.length > 0 ? 42 : 0,
  clusters: 4,
  not_ranked_because: null,
  entries,
  ...change,
});

export const lineup = (id: number, ...models: string[]): Lineup => ({
  id,
  name: "As the scoreboard says",
  created_at: "2027-01-01T00:00:00Z",
  made_from: null,
  dropped: false,
  agents: models.map((model, i) => ({ position: i + 1, role: "judge", model })),
});
