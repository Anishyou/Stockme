import {
  compareVersions,
  listAllLineups,
  showBeside,
  showCalibration,
  showLeaderboard,
  showScoreboard,
  partsOf,
  type Topic,
} from "../api/lab";
import type {
  BesideAll,
  Calibration,
  Duel,
  Leaderboard,
  Lineup,
  Question,
  Scoreboard,
  ScoredVersion,
} from "../api/types";
import { part, type Part } from "../lib/part";
import type { Place } from "./address";
import { ENOUGH, leftOut, madeUp } from "./words";

export interface Lab {
  topic: Topic;
  scoreboard: Scoreboard;
  lineups: Part<Lineup[]>;
  /** The two versions on the screen, or null if there are not that many */
  first: ScoredVersion | null;
  second: ScoredVersion | null;
  /** Null if there is nobody to compare the first one with */
  duel: Part<Duel> | null;
  /** The first one beside the base rate, Polymarket and one model alone */
  beside: Part<BesideAll> | null;
  /** Of the first and the second */
  calibrations: { version: ScoredVersion; report: Part<Calibration> }[];
  /** All models that judged */
  everyone: Part<Leaderboard>;
  /** What came of looking for a pair, if the owner did not choose one */
  search: Search | null;
  /** Test versions with a score that were passed over, because nobody chose them */
  passedOver: number;
  /** The same of versions that the owner dropped */
  droppedOver: number;
  /** Versions in the address that nothing is known about */
  unknown: string[];
  /** Forecasts of the other question about reports that are out, but without their result */
  missingElsewhere: Part<number>;
}

export interface Search {
  /** These are not the newest two, because those cannot be compared yet. */
  older: boolean;
  /** The comparison of the newest two, if it was asked for. It knows why it says nothing. */
  newest: Duel | null;
  /** Nothing was found, but not all pairs were tried. */
  gaveUp: boolean;
}

/**
 * From the newest to the oldest, but the teams before one model alone. The page is about our
 * agents, so it does not begin with a model that was only asked beside them.
 */
const teamsFirst = (versions: ScoredVersion[]) => [
  ...versions.filter((version) => version.one_model === null),
  ...versions.filter((version) => version.one_model !== null),
];

/**
 * Those that may stand on the page without having been chosen: versions with real models, as soon as
 * one of them has a score. The answers of test agents say nothing about any model.
 */
function realOnes(versions: ScoredVersion[], lineups: Lineup[] | null) {
  const tests = new Set(
    (lineups ?? []).filter((one) => ["all", "some"].includes(madeUp(one))).map((one) => one.id),
  );
  const real = versions.filter((version) => !tests.has(version.lineup_id));
  return real.some((version) => version.events > 0) ? real : versions;
}

/** Without those that the owner dropped, as long as another one has a score */
function withoutDropped(versions: ScoredVersion[], lineups: Lineup[] | null) {
  const dropped = new Set((lineups ?? []).flatMap((one) => (one.dropped ? [one.id] : [])));
  const others = versions.filter((version) => !dropped.has(version.lineup_id));
  return others.some((version) => version.events > 0) ? others : versions;
}

/** The two that were asked for. Where nothing was, the newest ones that have a score. */
function chooseVersions(
  versions: ScoredVersion[],
  usual: ScoredVersion[],
  one: string | null,
  two: string | null,
) {
  const find = (key: string | null) => versions.find((v) => v.version === key) ?? null;
  const newest = (but: string | null) =>
    teamsFirst(usual).find((v) => v.events > 0 && v.version !== but) ?? null;
  const asked = find(two);
  const first = find(one) ?? newest(asked?.version ?? null);
  const second = asked && asked !== first ? asked : newest(first?.version ?? null);
  // An address can name only the second, and that may be the only one with a score.
  return first ? { first, second } : { first: second, second: null };
}

/** All pairs of the newest five. Each one is a question to the service. */
const MOST_PAIRS = 10;

interface Pair {
  first: ScoredVersion;
  second: ScoredVersion;
}

interface Found extends Search {
  pair: Pair | null;
  duel: Duel | null;
}

/**
 * The newest two that can be compared. A version that was tried twice yesterday must not hide
 * what is known about the ones before.
 */
async function findPair(all: ScoredVersion[], topic: Topic): Promise<Found> {
  const versions = teamsFirst(all);
  const newest = versions.filter((v) => v.events > 0).slice(0, 2);
  // Versions with fewer results cannot share enough of them, so there is no need to ask.
  const able = versions.filter((v) => v.events >= ENOUGH);
  const pairs = able.flatMap((second, i) => able.slice(0, i).map((first) => ({ first, second })));
  let skipped: Duel | null = null;
  for (const pair of pairs.slice(0, MOST_PAIRS)) {
    const duel = await compareVersions(topic, pair.first.version, pair.second.version);
    const isNewest = pair.first === newest[0] && pair.second === newest[1];
    if (duel.comparison.verdict !== "not_enough_data") {
      return { pair, duel, older: !isNewest, newest: skipped, gaveUp: false };
    }
    if (isNewest) skipped = duel;
  }
  // The page then shows the newest two, whose comparison may be here already.
  const gaveUp = pairs.length > MOST_PAIRS;
  return { pair: null, duel: skipped, older: false, newest: skipped, gaveUp };
}

/**
 * Looks for a pair only if the scores are others than last time. So who comes back to the page
 * does not start up to ten comparisons again.
 */
export function pairFinder() {
  const last = new Map<string, { scores: string; found: Found }>();
  return async (versions: ScoredVersion[], topic: Topic): Promise<Found> => {
    const scores = JSON.stringify(versions.map((v) => [v.version, v.events, v.mean_brier]));
    const before = last.get(String(partsOf(topic)));
    if (before?.scores === scores) {
      // The scoreboard is new, and so are its versions. The comparison is asked for again.
      const { pair } = before.found;
      const now = (old: ScoredVersion) => versions.find((v) => v.version === old.version) ?? old;
      return {
        ...before.found,
        pair: pair && { first: now(pair.first), second: now(pair.second) },
        duel: null,
      };
    }
    const found = await findPair(versions, topic);
    last.set(String(partsOf(topic)), { scores, found });
    return found;
  };
}

/** Somebody records the results of reports, so what is missing there is worth a look. */
export const OTHER: Partial<Record<Question, Question>> = {
  eps_beat: "beats_index",
  beats_index: "eps_beat",
};

/** What the scores depend on. The leaderboard has a choice of its own. */
export type Versions = Omit<Place, "models">;

/**
 * What the page shows, as one answer. So a new choice replaces all parts at once, and they
 * never speak about different questions or versions. Only without the scoreboard there is
 * nothing to show.
 */
export async function loadLab(
  { first: one, second: two, ...topic }: Versions,
  find: ReturnType<typeof pairFinder>,
): Promise<Lab> {
  const other = OTHER[topic.question];
  const [scoreboard, elsewhere, lineups, everyone] = await Promise.all([
    showScoreboard(topic),
    other ? part(showScoreboard({ ...topic, question: other })) : null,
    part(listAllLineups()),
    part(showLeaderboard(topic)),
  ]);
  const { versions } = scoreboard;
  const real = realOnes(versions, lineups.data);
  const usual = withoutDropped(real, lineups.data);
  const free = one === null && two === null;
  // If the search fails, so does the comparison below, and that one says so.
  const found = free ? (await part(find(usual, topic))).data : null;
  const { first, second } = found?.pair ?? chooseVersions(versions, usual, one, two);
  const [duel, beside, calibrations] = await Promise.all([
    found?.duel
      ? { data: found.duel, problem: null }
      : first && second
        ? part(compareVersions(topic, first.version, second.version))
        : null,
    first ? part(showBeside(topic, first.version)) : null,
    Promise.all(
      [first, second]
        .filter((version) => version !== null)
        .map(async (version) => ({
          version,
          report: await part(showCalibration(topic, version.version)),
        })),
    ),
  ]);
  const known = new Set(versions.map((v) => v.version));
  return {
    topic,
    scoreboard,
    lineups,
    first,
    second,
    duel,
    beside,
    calibrations,
    everyone,
    search: found,
    passedOver:
      second === null ? versions.filter((v) => v.events > 0 && !real.includes(v)).length : 0,
    droppedOver: second === null ? real.filter((v) => v.events > 0 && !usual.includes(v)).length : 0,
    unknown: [one, two].filter((key) => key !== null && !known.has(key)) as string[],
    missingElsewhere:
      elsewhere === null
        ? { data: 0, problem: null }
        : elsewhere.data
          ? { data: leftOut(elsewhere.data.versions, "result_missing"), problem: null }
          : elsewhere,
  };
}
