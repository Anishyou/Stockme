import { Fragment, createElement, type ReactNode } from "react";
import type {
  Comparison,
  Duel,
  Interval,
  LeftOut,
  Lineup,
  Question,
  ScoredVersion,
} from "../api/types";
import { percent } from "../lib/decimal";
import { count, sentence } from "../lib/words";
import { isFake } from "../run/lineup";
import type { Lab } from "./loadLab";

/** "0.181". Nobody can use more digits, and fewer would hide most differences. */
export const score = (value: number) => value.toFixed(3);

/** Adding up many scores can leave a trace of rounding where there is no difference. */
const isNone = (value: number) => Math.abs(value) < 1e-9;
const isTiny = (value: number) => score(Math.abs(value)) === "0.000" && !isNone(value);

/** The size of a difference, without a sign. A tiny one is not shown as none. */
export const size = (value: number) =>
  isTiny(value) ? "less than 0.001" : score(Math.abs(value));

/** How an error stands to another one: "0.024 lower than", or "the same as" */
export function against(mean: number): string {
  if (isNone(mean)) return "the same as";
  return `${size(mean)} ${mean < 0 ? "lower" : "higher"} than`;
}

/** For tables: "−0.024", "+0.010". The sign of a tiny one stays, as it says which side it is on. */
export function signed(value: number): string {
  const sign = value < 0 ? "−" : value > 0 ? "+" : "";
  return sign + score(Math.abs(value));
}

/** Both scored the same on every single event, so there is nothing to give a range for. */
export const isSame = ({ low, high }: Interval) => isNone(low) && isNone(high);

/** "0.008 to 0.040 lower", "0.040 lower to 0.016 higher" */
export function range({ low, high }: Interval): string {
  if (isSame({ low, high })) return "no difference at all";
  const [from, to] = [size(low), size(high)];
  if (high < 0 || isNone(high)) return from === to ? `${to} lower` : `${to} to ${from} lower`;
  if (low > 0 || isNone(low)) return from === to ? `${to} higher` : `${from} to ${to} higher`;
  return `${from} lower to ${to} higher`;
}

/** What an error of this size means, for somebody who has never heard of a Brier score. */
export function meaning(value: number): string {
  const shown = score(value);
  const than =
    shown === "0.250"
      ? "is what always saying 50% scores"
      : `is ${value < 0.25 ? "better" : "worse"} than always saying 50%, which scores 0.250`;
  return `An error of ${shown} ${than}. Knowing every answer in advance would score 0.`;
}

export const share = (value: number) => `${percent(value.toFixed(6))}%`;

export const forecasts = (n: number) => count(n, "forecast");
export const events = (n: number) => count(n, "event");
export const results = (n: number) => count(n, "result");

const LONGEST = 44;

/** Cuts a long name. Its full length stands in the tables. */
export function short(name: string): string {
  const signs = Array.from(name);
  return signs.length > LONGEST ? `${signs.slice(0, LONGEST - 1).join("").trimEnd()}…` : name;
}

/**
 * Takes out the characters that turn the direction of what follows. Anybody can type a name,
 * and with them it could turn the numbers beside it around.
 */
export const plain = (name: string) => name.replace(/[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "");

/** The same as the element bdi, for lists that take nothing but text */
const apart = (name: string) => `\u2068${name}\u2069`;

/** A sentence with names in it. A name from right to left leaves the rest as it is. */
function say(words: TemplateStringsArray, ...parts: (string | { name: string })[]): ReactNode {
  const pieces = words.flatMap((word, i) => {
    const part = parts[i] ?? "";
    return [word, typeof part === "string" ? part : createElement("bdi", null, part.name)];
  });
  return createElement(Fragment, null, ...pieces);
}

export const QUESTIONS: Record<Question, string> = {
  eps_beat: "Beats the estimate",
  beats_index: "Beats the index",
  closes_above: "Closes above the level",
};

export type MadeUp = "all" | "some" | "none" | "unknown";

export interface Named {
  /** Short, and the only one of its kind on the page */
  name: string;
  full: string;
  /** For lists, which cut the end off where there is no room */
  option: string;
  madeUp: MadeUp;
}

function madeUp(lineup: Lineup | undefined): MadeUp {
  if (!lineup) return "unknown";
  const fakes = lineup.agents.filter((agent) => isFake(agent.model)).length;
  return fakes === 0 ? "none" : fakes === lineup.agents.length ? "all" : "some";
}

/**
 * Lineups are named after what is in them, so many have the same name. What tells them
 * apart is added, but only where it is needed.
 */
export function nameVersions(versions: ScoredVersion[], lineups: Lineup[]): Map<string, Named> {
  return new Map(
    versions.map((version) => {
      const same = versions.filter((v) => short(plain(v.lineup_name)) === short(plain(version.lineup_name)));
      const parts = [
        same.some((v) => v.lineup_id !== version.lineup_id) ? `lineup ${version.lineup_id}` : "",
        same.some(
          (v) => v.lineup_id === version.lineup_id && v.prompt_version !== version.prompt_version,
        )
          ? `prompt ${version.prompt_version}`
          : "",
      ].filter(Boolean);
      const what = parts.join(", ");
      const suffix = what ? ` (${what})` : "";
      const name = plain(version.lineup_name);
      return [
        version.version,
        {
          name: short(name) + suffix,
          full: name + suffix,
          option: (what && `${what.charAt(0).toUpperCase()}${what.slice(1)}: `) + apart(short(name)),
          madeUp: madeUp(lineups.find((lineup) => lineup.id === version.lineup_id)),
        },
      ];
    }),
  );
}

export const MADE_UP: Record<MadeUp, string> = {
  all: "Made up by free test models",
  some: "Partly made up by free test models",
  none: "",
  unknown: "Its models are not known here",
};

/** The service gives no range for fewer events than this. */
export const ENOUGH = 30;

const AGAINST_BASE_RATE: Record<Comparison["verdict"], string> = {
  first_better: "Better than the base rate",
  second_better: "Worse than the base rate",
  no_clear_difference: "Undecided",
  not_enough_data: "Cannot be told yet",
};

/** Many results from too few seasons are not too few results. */
const isShort = ({ verdict, shared_events: shared }: Comparison) =>
  verdict === "not_enough_data" && shared < ENOUGH;

/** How a version did against the base rate, in a few words */
export const didAgainst = (comparison: Comparison) =>
  isShort(comparison) ? "Too few results" : AGAINST_BASE_RATE[comparison.verdict];

const TOO_FEW = "Too few results to say anything";

export const isDecided = (verdict: Comparison["verdict"]) =>
  verdict === "first_better" || verdict === "second_better";

/** From here on the scoring maths found its ranges to be right about 95 times in 100. */
const SOLID = 150;

/** What to add to a finding, which can look surer than it is. Nothing once there is enough. */
export const caution = (shared: number) =>
  shared < SOLID
    ? `With fewer than ${SOLID} events a range can be too narrow if nearly all answers are the same, so take a finding with some care.`
    : "";

/** For every reason there is: too few results, too few seasons, or different questions */
const APART = "These two cannot be compared yet";

interface Summary {
  headline: string;
  text: ReactNode;
}

type Who = Pick<Named, "name">;

/** Who has the lower error so far. Never a verdict. */
function soFar(mean: number, first: Who, second: Who): ReactNode {
  const [low, high] = mean < 0 ? [first, second] : [second, first];
  if (isTiny(mean)) {
    return say`So far ${low} and ${high} are almost equal: the error of the former is lower by ${size(mean)}.`;
  }
  return say`So far ${low} has the lower error, by ${size(mean)} against ${high}.`;
}

/** What the page has to say first: which version is better, or that nobody can tell yet. */
export function summarise({ scoreboard, first, second, duel }: Lab, names: Map<string, Named>): Summary {
  const { versions } = scoreboard;
  const who = (version: ScoredVersion) => names.get(version.version) ?? { name: version.version };
  if (!first || !versions.some((v) => v.events > 0)) {
    return versions.length === 0
      ? {
          headline: "No forecasts yet",
          text: "The Lab shows which version forecasts better, how sure that is, and whether 70% means 70%.",
        }
      : { headline: "Nothing is scored yet", text: unscored(versions) };
  }
  if (!second || !duel) return ofOne(first, who(first));
  return duel.data
    ? ofTwo(duel.data, who(first), who(second))
    : { headline: "The comparison is missing", text: `It could not be loaded. ${sentence(duel.problem)}` };
}

/** What stands in the way of comparing the newest two versions */
export function obstacle({ comparison, different_estimates: different }: Duel): string {
  const { shared_events: shared, no_interval_because: why } = comparison;
  if (shared === 0 && different > 0) return "The newest two were asked about different estimates.";
  const more =
    different > 0 ? ` For ${events(different)} more, they were asked about different estimates.` : "";
  return `About the newest two: ${sentence(why ?? "There is no range yet")}${more}`;
}

/** Why there are versions but no score. Only the service knows, and it counts the reasons. */
function unscored(versions: ScoredVersion[]): string {
  const locked = versions.reduce((sum, version) => sum + leftOutOf(version), 0);
  if (locked === 0) return "There are runs, but none of them has locked a forecast for this question.";
  const waiting = leftOut(versions, "not_reported_yet") + leftOut(versions, "result_missing");
  return waiting === locked
    ? "Forecasts are locked, but none of them has a result to be measured against."
    : "Forecasts are locked, but none of them could be scored. The reasons stand below.";
}

const MANY = 10_000;

/** An estimate, so it is rounded up to two digits that mean something: 2083 is about 2,100. */
export function needed(more: number): string {
  const figure = (n: number) => n.toLocaleString("en-US");
  // The maths counts on new seasons. Any number from a single one would not decide it.
  const spread = "spread over new seasons and not all from one";
  if (more > MANY) return `More than ${figure(MANY)} further results are needed to tell, ${spread}.`;
  if (more === 1) return "About 1 more result is needed to tell, from a new season.";
  const step = 10 ** Math.max(0, String(more).length - 2);
  const about = figure(Math.ceil(more / step) * step);
  return `About ${about} more results are needed to tell, ${spread}.`;
}

function ofTwo(
  { comparison, further_results: further, different_estimates: different }: Duel,
  first: Who,
  second: Who,
): Summary {
  const { verdict, mean_difference: mean, interval, shared_events: shared } = comparison;
  const more = further?.more;
  if (shared === 0 && different > 0) {
    return {
      headline: APART,
      text: `Both have a score for the same ${events(different)}, but they were asked about different estimates there. So they did not answer the same question.`,
    };
  }
  if (verdict === "not_enough_data" || mean === null) {
    // Reasons can name something else than the number of results, so both are said.
    const least = more ? ` It takes at least ${more} more.` : "";
    return { headline: APART, text: `${sentence(comparison.no_interval_because ?? "There is no range yet")}${least}` };
  }
  if (verdict === "no_clear_difference") {
    const headline = "Undecided: either could be better";
    const on = `the ${events(shared)} that both forecast`;
    if (!more) {
      return {
        headline: "Undecided: both score the same so far",
        text: say`${first} and ${second} have the same average error on ${on}.`,
      };
    }
    return {
      headline,
      text: createElement(
        Fragment,
        null,
        soFar(mean, first, second),
        ` On ${on}, chance can explain that. ${needed(more)}`,
      ),
    };
  }
  const [better, worse] = verdict === "first_better" ? [first, second] : [second, first];
  return {
    headline: "One version forecasts better",
    text: say`${better} has the lower error, by ${size(mean)} against ${worse}, on ${events(shared)} that both forecast. Chance alone would hardly explain that${interval ? `: the 95% range is ${range(sideOf(interval, verdict))}` : ""}.`,
  };
}

/** Seen from the better one, so that its range reads as lower. */
const sideOf = ({ low, high }: Interval, verdict: Comparison["verdict"]): Interval =>
  verdict === "first_better" ? { low, high } : { low: -high, high: -low };

const ALONE: Record<Comparison["verdict"], string> = {
  first_better: "Better than the base rate",
  second_better: "Worse than the base rate",
  no_clear_difference: "Undecided: not proven better than the base rate",
  not_enough_data: "It cannot be told yet how good it is",
};

function ofOne(version: ScoredVersion, who: Who): Summary {
  const { mean_brier: own, base_rate: base } = version;
  if (!own || !base) {
    return { headline: TOO_FEW, text: say`${who} has no scored forecast yet.` };
  }
  const { verdict, no_interval_because: why } = base.comparison;
  const but = why ? ` ${sentence(why)}` : isDecided(verdict) ? ` ${caution(version.events)}` : "";
  return {
    headline: isShort(base.comparison) ? TOO_FEW : ALONE[verdict],
    text: say`${who} has an error of ${score(own.median)} after ${results(version.events)}. The base rate scores ${score(base.mean_brier)} on the same events.${but}`,
  };
}

/** From the one that needs a hand to the ones that are as they should be */
export const REASONS: { key: keyof LeftOut; name: string; why: string }[] = [
  {
    key: "result_missing",
    name: "Result missing",
    why: "The report is out, but nobody has recorded its result.",
  },
  {
    key: "not_reported_yet",
    name: "Not reported yet",
    why: "These wait for the report.",
  },
  {
    key: "locked_late",
    name: "Locked too late",
    why: "The report turned out to be earlier than the lock.",
  },
  {
    key: "not_first_run",
    name: "Not the first run",
    why: "Of several forecasts of a version for one report, the first counts.",
  },
  {
    key: "does_not_match",
    name: "Does not match",
    why: "The result is on another basis, in another currency or about another index.",
  },
];

/** How many forecasts of all these versions were left out for one reason */
export const leftOut = (versions: ScoredVersion[], reason: keyof LeftOut) =>
  versions.reduce((sum, version) => sum + version.left_out[reason], 0);

/** How many forecasts of one version were left out, for any reason */
export const leftOutOf = ({ left_out: own }: ScoredVersion) =>
  REASONS.reduce((sum, { key }) => sum + own[key], 0);
