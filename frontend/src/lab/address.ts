import { partsOf, type Topic } from "../api/lab";

/** What the owner chose. It stays in the address, so a reload or a bookmark brings it back. */
export interface Place extends Topic {
  /** Versions as the scoreboard names them, or null to leave the choice to the page */
  first: string | null;
  second: string | null;
  /** The only models on the leaderboard. Empty for all */
  models: string[];
}

/** The one that the address names, or else the first */
const pick = <T extends string>(named: string | null, all: [T, ...T[]]): T =>
  all.find((one) => one === named) ?? all[0];

export function readPlace(): Place {
  const query = new URLSearchParams(window.location.search);
  // "?first=" names nobody.
  const one = (key: string) => query.getAll(key).find((value) => value !== "") ?? null;
  return {
    question: pick(query.get("question"), ["eps_beat", "beats_index", "closes_above"]),
    horizon: pick(query.get("horizon"), ["week", "month", "quarter"]),
    level: pick(query.get("level"), ["last_close", "chosen"]),
    first: one("first"),
    second: one("second"),
    models: query.getAll("model").filter((model) => model !== ""),
  };
}

/** Another choice is not another page, so the Back button leads to where one came from. */
export function writePlace({ first, second, models, ...topic }: Place) {
  const query = new URLSearchParams(partsOf(topic));
  if (first !== null) query.set("first", first);
  if (second !== null) query.set("second", second);
  for (const model of models) query.append("model", model);
  window.history.replaceState(null, "", `?${query.toString()}`);
}
