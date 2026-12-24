import {
  compareVersions,
  listAllLineups,
  showCalibration,
  showLeaderboard,
  showScoreboard,
} from "../api/lab";
import type {
  Calibration,
  Duel,
  Leaderboard,
  Lineup,
  Question,
  Scoreboard,
  ScoredVersion,
} from "../api/types";
import { messageOf } from "../api/request";
import type { Place } from "./address";
import { ENOUGH, leftOut } from "./words";

/** One part of the page, or why it is missing. One that fails must not take the others along. */
export type Part<T> = { data: T; problem: null } | { data: null; problem: string };

async function part<T>(answer: Promise<T>): Promise<Part<T>> {
  try {
    return { data: await answer, problem: null };
  } catch (error) {
    return { data: null, problem: messageOf(error) };
  }
}

export interface Lab {
  question: Question;
  scoreboard: Scoreboard;
  lineups: Part<Lineup[]>;
  /** The two versions on the screen, or null if there are not that many */
  first: ScoredVersion | null;
  second: ScoredVersion | null;
  /** Null if there is nobody to compare the first one with */
  duel: Part<Duel> | null;
  /** Of the first and the second */
  calibrations: { version: ScoredVersion; report: Part<Calibration> }[];
  /** All models that judged */
  everyone: Part<Leaderboard>;
  /** What came of looking for a pair, if the owner did not choose one */
  search: Search | null;
  /** Versions in the address that nothing is known about */
  unknown: string[];
  /** Forecasts of the other question whose report is out, but not their result */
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

/** The two that were asked for. Where nothing was, the newest ones that have a score. */
function chooseVersions(versions: ScoredVersion[], place: Versions) {
  const find = (key: string | null) => versions.find((v) => v.version === key) ?? null;
  const newest = (but: string | null) =>
    versions.find((v) => v.events > 0 && v.version !== but) ?? null;
  const asked = find(place.second);
  const first = find(place.first) ?? newest(asked?.version ?? null);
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
async function findPair(versions: ScoredVersion[], question: Question): Promise<Found> {
  const newest = versions.filter((v) => v.events > 0).slice(0, 2);
  // Versions with fewer results cannot share enough of them, so there is no need to ask.
  const able = versions.filter((v) => v.events >= ENOUGH);
  const pairs = able.flatMap((second, i) => able.slice(0, i).map((first) => ({ first, second })));
  let skipped: Duel | null = null;
  for (const pair of pairs.slice(0, MOST_PAIRS)) {
    const duel = await compareVersions(question, pair.first.version, pair.second.version);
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
  const last = new Map<Question, { scores: string; found: Found }>();
  return async (versions: ScoredVersion[], question: Question): Promise<Found> => {
    const scores = JSON.stringify(versions.map((v) => [v.version, v.events, v.mean_brier]));
    const before = last.get(question);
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
    const found = await findPair(versions, question);
    last.set(question, { scores, found });
    return found;
  };
}

/** What the scores depend on. The leaderboard has a choice of its own. */
export type Versions = Pick<Place, "question" | "first" | "second">;

/**
 * What the page shows, as one answer. So a new choice replaces all parts at once, and they
 * never speak about different questions or versions. Only without the scoreboard there is
 * nothing to show.
 */
export async function loadLab(place: Versions, find: ReturnType<typeof pairFinder>): Promise<Lab> {
  const { question } = place;
  const [scoreboard, elsewhere, lineups, everyone] = await Promise.all([
    showScoreboard(question),
    part(showScoreboard(question === "eps_beat" ? "beats_index" : "eps_beat")),
    part(listAllLineups()),
    part(showLeaderboard(question)),
  ]);
  const { versions } = scoreboard;
  const free = place.first === null && place.second === null;
  // If the search fails, so does the comparison below, and that one says so.
  const found = free ? (await part(find(versions, question))).data : null;
  const { first, second } = found?.pair ?? chooseVersions(versions, place);
  const [duel, calibrations] = await Promise.all([
    found?.duel
      ? { data: found.duel, problem: null }
      : first && second
        ? part(compareVersions(question, first.version, second.version))
        : null,
    Promise.all(
      [first, second]
        .filter((version) => version !== null)
        .map(async (version) => ({
          version,
          report: await part(showCalibration(question, version.version)),
        })),
    ),
  ]);
  const known = new Set(versions.map((v) => v.version));
  return {
    question,
    scoreboard,
    lineups,
    first,
    second,
    duel,
    calibrations,
    everyone,
    search: found,
    unknown: [place.first, place.second].filter((key) => key !== null && !known.has(key)) as string[],
    missingElsewhere: elsewhere.data
      ? { data: leftOut(elsewhere.data.versions, "result_missing"), problem: null }
      : elsewhere,
  };
}
