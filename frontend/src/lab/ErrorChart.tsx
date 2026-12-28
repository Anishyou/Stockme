import { useState } from "react";
import type { ScoredVersion } from "../api/types";
import { usd } from "../lib/decimal";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { AsTable } from "./AsTable";
import css from "./ErrorChart.module.css";
import { Mark, type Look } from "./Mark";
import { limitFor, place } from "./scale";
import { Scale, Track } from "./Track";
import { things, type Terms } from "./terms";
import { usePoints } from "./usePoints";
import {
  MADE_UP,
  against,
  because,
  caution,
  compared,
  didAgainst,
  isDecided,
  isSame,
  leftOutOf,
  range,
  score,
  signed,
  type Named,
} from "./words";

interface Props {
  versions: ScoredVersion[];
  names: Map<string, Named>;
  first: ScoredVersion;
  second: ScoredVersion | null;
  terms: Terms;
}

/** So many versions fit beside the calibration. The rest is one press away. */
const AT_ONCE = 6;

/** With so many, one that looks better or worse by luck alone is to be expected. */
const MANY = 10;

/** A version with a score, taken apart into what its row shows */
function read(version: ScoredVersion) {
  const { mean_brier: own, base_rate: base } = version;
  const mean = base?.comparison.mean_difference;
  if (!own || !base || typeof mean !== "number") return null;
  return { version, error: errorBeside(base), base, mean, interval: base.comparison.interval };
}

type AgainstBase = NonNullable<ScoredVersion["base_rate"]>;

/** On the compared events only. On all of its events, the error would not belong to the difference. */
const errorBeside = ({ mean_brier: other, comparison }: AgainstBase) => other + (comparison.mean_difference ?? 0);

const cost = ({ cost_usd, runs }: ScoredVersion) =>
  /[1-9]/.test(cost_usd) ? `${usd(cost_usd)} for ${count(runs, "run")}` : `${count(runs, "run")}, no cost`;

/**
 * Each version beside the base rate on its own events. Its error alone would not do: versions
 * are scored on different events, and some events are harder than others.
 */
export function ErrorChart({ versions, names, first, second, terms }: Props) {
  const [all, setAll] = useState(false);
  const look = (version: string): Look =>
    version === first.version ? "first" : version === second?.version ? "second" : "other";
  const everyone = versions.map(read).filter((row) => row !== null);
  // The answers of test agents are made up. They show if somebody chose them or if nothing else is there.
  const isTest = ({ version: { version } }: { version: ScoredVersion }) =>
    ["all", "some"].includes(names.get(version)?.madeUp ?? "");
  const real = everyone.filter((row) => !isTest(row) || look(row.version.version) !== "other");
  const scored = everyone.some((row) => !isTest(row)) ? real : everyone;
  const hides = new Set(everyone.filter((row) => !scored.includes(row)).map(({ version: v }) => v.version));
  // The two that are compared always show. Of the others, the newest do.
  const others = scored.filter(({ version: v }) => look(v.version) === "other");
  const hidden = new Set(all ? [] : others.slice(AT_ONCE - (scored.length - others.length)));
  const rows = scored.filter((row) => !hidden.has(row));
  const decided = scored.filter(({ base }) => isDecided(base.comparison.verdict));
  const fewest = Math.min(...decided.map(({ version: v }) => compared(v)));
  // The scale covers all versions, so that it stays when more of them appear.
  const limit = limitFor(scored);
  const point = usePoints(rows.length);
  const incomparable = versions.filter((v) => v.mean_brier && !v.base_rate).length;

  return (
    <section aria-labelledby="error" className={css.card}>
      <div>
        <h2 id="error">
          {versions.length > 1 ? "All versions" : "This version"} against {terms.base}
        </h2>
        <p className={css.lead}>
          The dot is the difference so far, the line is how sure that is. Further left is better.
        </p>
      </div>
      <div>
        <div className={css.head} aria-hidden="true">
          <span>Error</span>
        </div>
        <ul data-points="" aria-label="Versions, newest first">
          {rows.map(({ version, error, base, mean, interval }, i) => {
            const named = names.get(version.version);
            const at = place(mean, limit);
            const gap = `${against(mean)} ${terms.base}`;
            const detail = interval
              ? isSame(interval)
                ? `${gap} on every ${terms.thing}`
                : `${gap}, 95% range: ${range(interval)}`
              : `${gap}. ${because(base.comparison.no_interval_because ?? "No range yet", terms)}`;
            return (
              <li key={version.version} className={css.row}>
                <div className={css.name}>
                  {look(version.version) !== "other" && <Mark look={look(version.version)} />}
                  <bdi title={named?.full}>{named?.name}</bdi>
                </div>
                <div className={css.plot}>
                  <button
                    {...point(i)}
                    aria-label={`${named?.name ?? ""}: error ${score(error)}, ${detail}`}
                  >
                    <Track mean={mean} interval={interval} limit={limit} look={look(version.version)} />
                  </button>
                  <span
                    aria-hidden="true"
                    className={css.tip}
                    style={{ left: `${at}%`, transform: `translateX(-${at}%)` }}
                  >
                    {detail}
                  </span>
                </div>
                <span className={`${css.value ?? ""} ${interval ? "" : (css.early ?? "")}`}>
                  {score(error)}
                </span>
                <p className={css.about}>
                  {didAgainst(base.comparison, terms)},{" "}
                  {compared(version) < version.events && `${compared(version)} of `}
                  {things(version.events, terms).replace(" ", "\u00a0")}
                  {compared(version) < version.events && " compared"}
                  {named?.dropped && ". Dropped"}
                  {named && named.madeUp !== "none" && <>. {MADE_UP[named.madeUp]}</>}
                </p>
              </li>
            );
          })}
        </ul>
        <div className={css.scale}>
          <Scale left={`${limit} better`} middle={terms.baseName} right={`${limit} worse`} />
        </div>
      </div>
      {scored.length > AT_ONCE && (
        <Button
          look="quiet"
          className={css.more ?? ""}
          onClick={() => {
            setAll(!all);
          }}
        >
          {all ? "Show fewer versions" : `Show all ${scored.length} versions`}
        </Button>
      )}
      <div className={css.notes}>
        {hides.size > 0 && (
          <p>
            {count(hides.size, "test version is", "test versions are")} left out, because {hides.size > 1 ? "their" : "its"} answers
            are made up. One that you choose above shows here too.
          </p>
        )}
        {versions.length > 1 && (
          <p>Each version has its own {terms.thing}s, so this is no ranking.</p>
        )}
        <details className={css.working}>
          <summary>How this is worked out</summary>
          <p>
            Lines show where the true difference to {terms.base} probably is.{" "}
            {versions.length > 1
            ? "To compare two versions, choose them above."
            : `A second version on the same ${terms.subject}s would show whether a change helps.`}
          </p>
        {incomparable > 0 && (
          <p>
            {count(incomparable, "version has", "versions have")} scores, but none that can be
            compared with {terms.base}. The reasons stand below.
          </p>
        )}
        {/* A single version has this right below the title of the page. */}
        {second && decided.length > 0 && caution(fewest, terms) && <p>{caution(fewest, terms)}</p>}
        {decided.length > 0 && scored.filter((row) => row.interval).length >= MANY && (
          <p>
            Of 20 versions that are no better or worse than {terms.base}, about one still looks so by
            luck alone. With this many versions, expect some of that here.
          </p>
        )}
        </details>
        <AsTable
          caption={`Error of each version and of ${terms.base} on the same ${terms.thing}s`}
          head={[
            "Version",
            "Finding",
            "Compared",
            "Error",
            terms.baseName,
            "Difference",
            "95% range",
            `All scored ${terms.thing}s`,
            "Error on all",
            "Geometric mean on all",
            "Simple mean on all",
            "Left out",
            terms.isPrice ? "Cost" : "Cost, both questions",
          ]}
          rows={versions.filter((version) => !hides.has(version.version)).map((version) => {
            const { mean_brier: own, base_rate: base } = version;
            const against = base?.comparison;
            const known = base && base.comparison.mean_difference !== null ? base : null;
            const shown = known && { error: score(errorBeside(known)), other: score(known.mean_brier) };
            return {
              key: version.version,
              cells: [
                <bdi key="name">{names.get(version.version)?.full}</bdi>,
                against ? didAgainst(against, terms) : own ? "Not compared" : "Nothing scored",
                base ? compared(version) : "–",
                shown?.error ?? "–",
                shown?.other ?? "–",
                // Of the two as they stand here, so that the row adds up.
                shown ? signed(Number(shown.error) - Number(shown.other)) : "–",
                against?.interval
                  ? `${signed(against.interval.low)} to ${signed(against.interval.high)}`
                  : "–",
                version.events,
                own ? score(own.median) : "–",
                own ? score(own.geometric_mean) : "–",
                own ? score(own.mean) : "–",
                leftOutOf(version),
                cost(version),
              ],
            };
          })}
        />
      </div>
    </section>
  );
}
