import { request } from "./request";
import type { Calibration, Duel, Leaderboard, Lineup, Question, Scoreboard } from "./types";

function ask<T>(page: string, question: Question, more: [string, string][] = []) {
  const query = new URLSearchParams([["question", question], ...more]);
  return request<T>("GET", `/lab/${page}?${query.toString()}`);
}

export const showScoreboard = (question: Question) => ask<Scoreboard>("scoreboard", question);

/** Versions are named as on the scoreboard, such as 12:1. */
export const compareVersions = (question: Question, first: string, second: string) =>
  ask<Duel>("compare", question, [
    ["first", first],
    ["second", second],
  ]);

export const showCalibration = (question: Question, version: string) =>
  ask<Calibration>("calibration", question, [["version", version]]);

/** Without names, all models that judged. */
export const showLeaderboard = (question: Question, models: string[] = []) =>
  ask<Leaderboard>(
    "leaderboard",
    question,
    models.map((model): [string, string] => ["model", model]),
  );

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
