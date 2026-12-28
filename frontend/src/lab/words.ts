import { Fragment, createElement, type ReactNode } from "react";
import type {
  Comparison,
  Duel,
  Interval,
  LeftOut,
  Lineup,
  Question,
  ScoredVersion,
  WithoutBaseRate,
} from "../api/types";
import { percent } from "../lib/decimal";
import { apart, capital, count, plain, sentence } from "../lib/words";
import { isFake } from "../run/lineup";
import { teamOption } from "../teams/name";
import type { Lab } from "./loadLab";
import { whatDiffers } from "./teams";
import { termsOf, things, type Terms } from "./terms";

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

export const share = (value: number) => `${percent(value.toFixed(6))}%`;

export const forecasts = (n: number) => count(n, "forecast");
export const results = (n: number) => count(n, "result");

const LONGEST = 44;

/** Cuts a long name after a whole word, if it has any. Its full length stands in the tables. */
export function short(name: string): string {
  const signs = Array.from(name);
  if (signs.length <= LONGEST) return name;
  const room = signs.slice(0, LONGEST - 1).join("");
  const words = signs.slice(0, LONGEST).join("").replace(/[\s,]+\S*$/, "");
  // Without a space in the second half, a cut inside a word says more.
  return `${Array.from(words).length < LONGEST / 2 || words.length > room.length ? room : words}…`;
}

/** A sentence with names in it. A name from right to left leaves the rest as it is. */
function say(words: TemplateStringsArray, ...parts: (string | { name: string })[]): ReactNode {
  const pieces = words.flatMap((word, i) => {
    const part = parts[i] ?? "";
    if (typeof part === "string") return [word, part];
    const starts = i === 0 && word === "" && /^team \d/.test(part.name);
    return [word, createElement("bdi", null, starts ? capital(part.name) : part.name)];
  });
  return createElement(Fragment, null, ...pieces);
}

export const QUESTIONS: Record<Question, string> = {
  eps_beat: "Beats the estimate",
  beats_index: "Beats the index",
  closes_above: "Share price",
};

export type MadeUp = "all" | "some" | "none" | "unknown";

export interface Named {
  /** Short, and the only one of its kind on the page */
  name: string;
  full: string;
  /** For a sentence: a name that is not cut, or else the number of the team */
  brief: string;
  /** For lists, which cut the end off where there is no room */
  option: string;
  madeUp: MadeUp;
  /** The owner dropped this team at the end of its test. */
  dropped: boolean;
}

export function madeUp(lineup: Lineup | undefined): MadeUp {
  if (!lineup) return "unknown";
  const fakes = lineup.agents.filter((agent) => isFake(agent.model)).length;
  return fakes === 0 ? "none" : fakes === lineup.agents.length ? "all" : "some";
}

/**
 * Lineups are named after what is in them, so many have the same name. What tells them
 * apart is added, but only where it is needed: the models that differ, or else their number.
 */
export function nameVersions(versions: ScoredVersion[], lineups: Lineup[]): Map<string, Named> {
  return new Map(
    versions.map((version) => {
      const name = plain(version.lineup_name);
      const isCut = short(name) !== name;
      const same = versions.filter((v) => short(plain(v.lineup_name)) === short(name));
      const needsNumber = isCut || versions.some((v) => v.made_from?.lineup_id === version.lineup_id);
      const number = `team ${version.lineup_id}`;
      const differs = same.some((v) => v.lineup_id !== version.lineup_id)
        ? (whatDiffers(same.map((v) => v.lineup_id), lineups).get(version.lineup_id) ?? number)
        : "";
      const prompts = [
        same.some(
          (v) => v.lineup_id === version.lineup_id && v.prompt_version !== version.prompt_version,
        )
          ? `prompt ${version.prompt_version}`
          : "",
      ];
      const inOne = (...parts: string[]) => parts.filter(Boolean).join(", ");
      // Its agents are those of another team, and a cut name does not say so.
      const which = version.made_from ? `${number} with your instruction` : needsNumber ? number : differs;
      const what = inOne(which, ...prompts);
      const suffix = what ? ` (${what})` : "";
      const lineup = lineups.find(({ id }) => id === version.lineup_id);
      return [
        version.version,
        {
          name: short(name) + suffix,
          full: name + suffix,
          brief: version.made_from || needsNumber || differs === number ? inOne(number, ...prompts) : name + suffix,
          option: lineup
            ? teamOption(lineup, inOne(...prompts))
            : `Team ${version.lineup_id}${prompts[0] ? `, ${prompts[0]}` : ""}: ${apart(name)}`,
          madeUp: madeUp(lineup),
          dropped: lineup?.dropped ?? false,
        },
      ];
    }),
  );
}

export const MADE_UP: Record<MadeUp, string> = {
  all: "Test, made up by fake agents",
  some: "Test, partly made up by fake agents",
  none: "",
  unknown: "Its models are not known here",
};

/** The service gives no range for fewer events than this. */
export const ENOUGH = 30;

const verdictOn = (verdict: Comparison["verdict"], base: string) =>
  ({
    first_better: `Better than ${base}`,
    second_better: `Worse than ${base}`,
    no_clear_difference: "Undecided",
    not_enough_data: "Cannot be told yet",
  })[verdict];

/** Many results from too few seasons are not too few results. */
const isShort = ({ verdict, shared_events: shared }: Comparison) =>
  verdict === "not_enough_data" && shared < ENOUGH;

/** How a version did against the forecaster to beat, in a few words */
export const didAgainst = (comparison: Comparison, { base }: Terms) =>
  isShort(comparison) ? "Too few results" : verdictOn(comparison.verdict, base);

/** Why there is no range. The service calls all that is forecast events. */
export const because = (why: string, { thing }: Terms) => why.replace(/^Shared events/, `Shared ${thing}s`);

export const isDecided = (verdict: Comparison["verdict"]) =>
  verdict === "first_better" || verdict === "second_better";

/** From here on the scoring maths found its ranges to be right about 95 times in 100. */
export const SOLID = 150;

/** What to add to a finding, which can look surer than it is. Nothing once there is enough. */
export const caution = (shared: number, { thing }: Terms) =>
  shared < SOLID
    ? `With fewer than ${SOLID} ${thing}s a range can be too narrow if nearly all answers are the same, so take a finding with some care.`
    : "";

interface Summary {
  headline: ReactNode;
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

/** For every reason there is: too few results, or all of them from too few seasons */
const tooEarly = (first: Who, second: Who | string) =>
  say`Too early to say whether ${first} is better than ${second}`;

/** What the page has to say first: which version is better, or that nobody can tell yet. */
export function summarise(
  { topic, scoreboard, first, second, duel }: Lab,
  names: Map<string, Named>,
): Summary {
  const terms = termsOf(topic);
  const { versions } = scoreboard;
  const who = (version: ScoredVersion) => ({ name: names.get(version.version)?.brief ?? version.version });
  if (!first || !versions.some((v) => v.events > 0)) {
    return versions.length === 0
      ? {
          headline: "No forecasts yet",
          text: "The Lab shows which version forecasts better, how sure that is, and whether 70% means 70%.",
        }
      : { headline: "Nothing is scored yet", text: unscored(versions) };
  }
  if (!second || !duel) return ofOne(first, who(first), terms);
  return duel.data
    ? ofTwo(duel.data, who(first), who(second), terms)
    : { headline: "The comparison is missing", text: `It could not be loaded. ${sentence(duel.problem)}` };
}

/** Both were asked the same, but the later one could know a newer price. */
const LATER = "the exchange opened or closed between the two locks, so the later one could know more";

/** For a team and one model alone, as on the page of a question, and for the test of an idea */
const OTHERWISE_READ = "the two did not read the same documents, so one of them could know more";

/** A new lineup is no new model. For the same pairs only. */
const ANSWERED_BEFORE = "the same model had answered alone before, and only its first answer can count";

/** What the old team did before can have led to the instruction of the new one. */
const BEFORE_SAVED = "one of the two had answered before the new team was saved";

/** Why events with the same question are left out of a comparison, and how many */
export const unfair = (duel: Duel): { n: number; why: string; also: string }[] =>
  [
    { n: duel.before_saved, why: BEFORE_SAVED, also: "So they say nothing about the instruction." },
    { n: duel.different_sessions, why: LATER, also: "So a comparison would not be fair." },
    { n: duel.different_documents, why: OTHERWISE_READ, also: "So a comparison would not be fair." },
    { n: duel.answered_before, why: ANSWERED_BEFORE, also: "" },
  ].flatMap(({ n, ...rest }) => (n ? [{ n, ...rest }] : []));

/** What stands in the way of comparing the newest two versions */
export function obstacle(duel: Duel, terms: Terms): string {
  const { shared_events: shared, no_interval_because: why } = duel.comparison;
  const { different_estimates: different } = duel;
  const [unlike] = unfair(duel);
  if (shared === 0 && different > 0) return "The newest two were asked about different estimates.";
  if (shared === 0 && unlike) return `The newest two cannot be compared: each time, ${unlike.why}.`;
  const more =
    different > 0
      ? ` For ${things(different, terms)} more, they were asked about different estimates.`
      : unlike
        ? ` For ${things(unlike.n, terms)} more, ${unlike.why}.`
        : "";
  return `About the newest two: ${sentence(because(why ?? "There is no range yet", terms))}${more}`;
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
export function needed(more: number, { block }: Terms): string {
  const figure = (n: number) => n.toLocaleString("en-US");
  // The maths counts on new seasons or months. Any number from a single one would not decide it.
  const spread = `spread over new ${block}s and not all from one`;
  if (more > MANY) return `More than ${figure(MANY)} further results are needed to tell, ${spread}.`;
  if (more === 1) return `About 1 more result is needed to tell, from a new ${block}.`;
  const step = 10 ** Math.max(0, String(more).length - 2);
  const about = figure(Math.ceil(more / step) * step);
  return `About ${about} more results are needed to tell, ${spread}.`;
}

function ofTwo(duel: Duel, first: Who, second: Who, terms: Terms): Summary {
  const { comparison, further_results: further, different_estimates: different } = duel;
  const [unlike] = unfair(duel);
  const { verdict, mean_difference: mean, interval, shared_events: shared } = comparison;
  const more = further?.more;
  if (shared === 0 && different > 0) {
    return {
      headline: say`${first} and ${second} cannot be compared yet`,
      text: `Both have a score for the same ${things(different, terms)}, but they were asked about different estimates there. So they did not answer the same question.`,
    };
  }
  if (shared === 0 && unlike) {
    return {
      headline: say`${first} and ${second} cannot be compared yet`,
      text: `Both have a score for the same ${things(unlike.n, terms)}, but each time ${unlike.why}. ${unlike.also}`.trim(),
    };
  }
  if (verdict === "not_enough_data" || mean === null) {
    // Reasons can name something else than the number of results, so both are said.
    const least = more ? ` It takes at least ${more} more.` : "";
    return { headline: tooEarly(first, second), text: `${sentence(because(comparison.no_interval_because ?? "There is no range yet", terms))}${least}` };
  }
  if (verdict === "no_clear_difference") {
    const on = `the ${things(shared, terms)} that both forecast`;
    if (!more) {
      return {
        headline: say`So far ${first} and ${second} are equally good`,
        text: `They have the same average error on ${on}.`,
      };
    }
    return {
      headline: say`Undecided: ${first} or ${second} could be better`,
      text: createElement(
        Fragment,
        null,
        soFar(mean, first, second),
        ` On ${on}, chance can explain that. ${needed(more, terms)}`,
      ),
    };
  }
  const [better, worse] = verdict === "first_better" ? [first, second] : [second, first];
  return {
    headline: say`${better} forecasts better than ${worse}`,
    text: say`${better} has the lower error, by ${size(mean)} against ${worse}, on ${things(shared, terms)} that both forecast. Chance alone would hardly explain that${interval ? `: the 95% range is ${range(sideOf(interval, verdict))}` : ""}.`,
  };
}

/** Seen from the better one, so that its range reads as lower. */
const sideOf = ({ low, high }: Interval, verdict: Comparison["verdict"]): Interval =>
  verdict === "first_better" ? { low, high } : { low: -high, high: -low };

/** How many of its scores the forecaster to beat has an answer to as well */
export const compared = (version: ScoredVersion) => {
  const { during_trading = 0, closes_missing = 0 } = version.without_base_rate ?? {};
  return version.events - during_trading - closes_missing;
};

const EXTRA = [
  ["during_trading", "locked during trading hours, when a newer price than the last close could be known"],
  ["closes_missing", "had too few closing prices stored from before the lock"],
] as const satisfies [keyof WithoutBaseRate, string][];

/** Why some scores of share prices stand beside nothing. "2 forecasts locked during trading hours, ..." */
export function uncompared(versions: ScoredVersion[]): { n: number; why: string }[] {
  return EXTRA.map(([key, why]) => ({
    n: versions.reduce((sum, version) => sum + (version.without_base_rate?.[key] ?? 0), 0),
    why,
  })).filter(({ n }) => n > 0);
}

function ofOne(version: ScoredVersion, who: Who, terms: Terms): Summary {
  const { mean_brier: own, base_rate: base } = version;
  if (!own) {
    return { headline: "Nothing is scored yet", text: say`${who} has no scored forecast yet.` };
  }
  const error = `${score(own.median)} after ${results(version.events)}`;
  if (!base) {
    return {
      headline: say`Too early to say how good ${who} is`,
      text: say`${who} has an error of ${error}. It cannot be compared with ${terms.base}: all its forecasts locked during trading hours, or closing prices from before the lock are missing.`,
    };
  }
  const { verdict, no_interval_because: why, mean_difference: mean } = base.comparison;
  const but = why
    ? ` ${sentence(because(why, terms))}`
    : isDecided(verdict)
      ? ` ${caution(compared(version), terms)}`
      : "";
  const [n, all] = [compared(version), version.events];
  const beside =
    n < all && mean !== null
      ? `Only ${n} of them can be compared with ${terms.base}. There its error is ${against(mean)} that.`
      : `${capital(terms.base)} scores ${score(base.mean_brier)} on the same ${terms.thing}s.`;
  return {
    headline:
      verdict === "not_enough_data"
        ? tooEarly(who, terms.base)
        : verdict === "no_clear_difference"
          ? say`Undecided: ${who} is not proven better than ${terms.base}`
          : say`${who} is ${verdict === "first_better" ? "better" : "worse"} than ${terms.base}`,
    text: say`${who} has an error of ${error}. ${beside}${but}`,
  };
}

/** How many forecasts of all these versions were left out for one reason */
export const leftOut = (versions: ScoredVersion[], reason: keyof LeftOut) =>
  versions.reduce((sum, version) => sum + version.left_out[reason], 0);

/** How many forecasts of one version were left out, for any reason */
export const leftOutOf = ({ left_out: own }: ScoredVersion) =>
  Object.values(own).reduce((sum, n) => sum + n, 0);
