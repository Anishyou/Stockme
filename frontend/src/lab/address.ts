import type { Question } from "../api/types";

/** What the owner chose. It stays in the address, so a reload or a bookmark brings it back. */
export interface Place {
  question: Question;
  /** Versions as the scoreboard names them, or null to leave the choice to the page */
  first: string | null;
  second: string | null;
  /** The only models on the leaderboard. Empty for all */
  models: string[];
}

export function readPlace(): Place {
  const query = new URLSearchParams(window.location.search);
  // "?first=" names nobody.
  const one = (key: string) => query.getAll(key).find((value) => value !== "") ?? null;
  return {
    question: query.get("question") === "beats_index" ? "beats_index" : "eps_beat",
    first: one("first"),
    second: one("second"),
    models: query.getAll("model").filter((model) => model !== ""),
  };
}

/** Another choice is not another page, so the Back button leads to where one came from. */
export function writePlace({ question, first, second, models }: Place) {
  const query = new URLSearchParams({ question });
  if (first !== null) query.set("first", first);
  if (second !== null) query.set("second", second);
  for (const model of models) query.append("model", model);
  window.history.replaceState(null, "", `?${query.toString()}`);
}
