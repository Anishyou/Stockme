import { request } from "./request";
import type {
  BesideAll,
  Calibration,
  Duel,
  Horizon,
  IdeaTests,
  Leaderboard,
  LevelKind,
  Lineup,
  Question,
  Scoreboard,
  VersionDecision,
} from "./types";

/** What scores are about. Forecasts are never put together across two of these. */
export interface Topic {
  question: Question;
  /** These two matter only for share prices. The choice stays while another question is on. */
  horizon: Horizon;
  level: LevelKind;
}

function ask<T>(page: string, topic: Topic, more: [string, string][] = []) {
  const query = new URLSearchParams([...partsOf(topic), ...more]);
  return request<T>("GET", `/lab/${page}?${query.toString()}`);
}

/** The API refuses a horizon where there is none. */
export const partsOf = ({ question, horizon, level }: Topic): [string, string][] => [
  ["question", question],
  ...(question === "closes_above"
    ? ([
        ["horizon", horizon],
        ["level", level],
      ] satisfies [string, string][])
    : []),
];

export const isSameTopic = (a: Topic, b: Topic) =>
  JSON.stringify(partsOf(a)) === JSON.stringify(partsOf(b));

export const showScoreboard = (topic: Topic) => ask<Scoreboard>("scoreboard", topic);

/** Versions are named as on the scoreboard, such as 12:1. */
export const compareVersions = (topic: Topic, first: string, second: string) =>
  ask<Duel>("compare", topic, [
    ["first", first],
    ["second", second],
  ]);

/** The version beside the base rate, Polymarket and each model alone, on shared events only */
export const showBeside = (topic: Topic, version: string) =>
  ask<BesideAll>("beside", topic, [["version", version]]);

export const showCalibration = (topic: Topic, version: string) =>
  ask<Calibration>("calibration", topic, [["version", version]]);

/** Without names, all models that judged. */
export const showLeaderboard = (topic: Topic, models: string[] = []) =>
  ask<Leaderboard>(
    "leaderboard",
    topic,
    models.map((model): [string, string] => ["model", model]),
  );

/** Every new version of a team against the one that it was made from */
export const showTests = (topic: Topic) => ask<IdeaTests>("tests", topic);

/** "keep" and "drop" end the test, and "open" takes it back. Nothing else changes. */
export const decideTest = (lineup: number, decision: VersionDecision) =>
  request("PUT", `/lab/tests/${lineup}`, { body: { decision } });

const PAGE = 500;

/** All of them, because the Lab has to know of every version whether its models are real. */
export async function listAllLineups(): Promise<Lineup[]> {
  const all: Lineup[] = [];
  for (;;) {
    const page = await request<Lineup[]>("GET", `/lineups?limit=${PAGE}&offset=${all.length}`);
    all.push(...page);
    if (page.length < PAGE) return all;
  }
}
