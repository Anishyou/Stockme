import { useEffect, useState, type CSSProperties } from "react";
import { useInView, useReducedMotion } from "../lib/browser";
import switchCss from "../run/QuestionSwitch.module.css";
import { AsTable } from "./AsTable";
import { Failed } from "./Failed";
import type { Lab } from "./loadLab";
import css from "./Calibration.module.css";
import { Mark } from "./Mark";
import { spread } from "./spread";
import { usePoints } from "./usePoints";
import { forecasts, share, type Named } from "./words";

interface Props {
  /** Of the first version and, if there is one, of the second */
  reports: Lab["calibrations"];
  names: Map<string, Named>;
  onRetry: () => void;
}

/** So many in one group deserve the largest dot, even if others have no more. */
const MANY = 20;

/** From 24 to 46 pixels. The area grows with the number of forecasts. */
const diameter = (n: number, most: number) =>
  Math.max(24, Math.round(46 * Math.sqrt(n / Math.max(most, MANY))));

/** As in the style sheet */
const HEIGHT = 300;
/** The width changes with the page. What can be read on a small phone can be read anywhere. */
const NARROWEST = 240;

/** Fewer forecasts than this in a group can end up anywhere by chance. */
const FEW = 10;

/** What was claimed against what happened, for one of the two versions at a time. */
export function Calibration({ reports, names, onRetry }: Props) {
  const [wanted, setWanted] = useState(0);
  const reduced = useReducedMotion();
  const [ref, inView] = useInView(0.3);
  const [played, setPlayed] = useState(false);
  // The move from claim to outcome is the point of this chart, so it waits until it is seen.
  useEffect(() => {
    if (!inView || played) return;
    const timer = setTimeout(() => {
      setPlayed(true);
    }, 500);
    return () => {
      clearTimeout(timer);
    };
  }, [inView, played]);
  const arrived = reduced || played;

  const shown = wanted < reports.length ? wanted : 0;
  const current = reports[shown];
  const report = current?.report.data;
  const groups = (report?.groups ?? []).flatMap((group) => {
    const { mean_forecast: said, share_of_yes: happened } = group;
    return said === null || happened === null ? [] : [{ ...group, said, happened }];
  });
  const point = usePoints(groups.length);
  if (!current) return null;
  const most = Math.max(...groups.map((group) => group.forecasts));
  const aside = spread(
    groups.map((group) => ({
      x: group.said * NARROWEST,
      y: group.happened * HEIGHT,
      size: diameter(group.forecasts, most),
    })),
    NARROWEST,
  );
  const few = groups.filter((group) => group.forecasts < FEW).length;
  const name = names.get(current.version.version)?.name ?? "";

  return (
    <section aria-labelledby="calibration" className={css.card}>
      <div>
        <h2 id="calibration">When it says 70%, does it happen 70%?</h2>
        <p className={css.lead}>
          Each dot shows how often the answer was yes after such a claim. Its distance from the dashed
          line is how far off the claim was, and its number how many forecasts are behind it.
        </p>
      </div>
      {reports.length > 1 && (
        <div role="group" aria-label="Whose forecasts" className={`${switchCss.switch ?? ""} ${css.switch ?? ""}`}>
          {reports.map(({ version: { version } }, i) => (
            <button
              key={version}
              type="button"
              aria-pressed={i === shown}
              onClick={() => {
                setWanted(i);
              }}
            >
              {i === 0 ? "First version" : "Second version"}
            </button>
          ))}
        </div>
      )}
      <p className={css.whose}>
        <Mark look={shown === 0 ? "first" : "second"} />
        <strong>
          <bdi>{name}</bdi>
        </strong>
      </p>
      {current.report.problem !== null ? (
        <Failed what="Its calibration" problem={current.report.problem} onRetry={onRetry} />
      ) : groups.length === 0 ? (
        <p className={css.lead}>None of its forecasts is scored yet.</p>
      ) : (
        <>
          <div
            // Before the move the dots stand where the claims are, which would look perfect.
            data-stage={arrived ? "outcomes" : inView ? "claims" : "unseen"}
            className={css.plot}
            ref={ref} role="group"
            aria-label={`Calibration of ${name}`}
            data-points=""
          >
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <path className={css.grid} d="M0 50H100M50 0V100" />
              <path className={css.honest} d="M0 100L100 0" />
            </svg>
            {groups.map(({ low, said, happened, forecasts: n }, i) => {
              const x = said * 100;
              const y = (arrived ? happened : said) * 100;
              const step = aside[i] ?? 0;
              // From the claim on the dashed line to the dot, even if that had to step aside
              const up = happened >= said;
              const gap = Math.abs(happened - said) * HEIGHT;
              const line = Math.hypot(gap, step);
              const lean = Math.atan2(step, gap) * (up ? 1 : -1);
              const text = `Said ${share(said)}, happened ${share(happened)}, ${forecasts(n)}`;
              const style = {
                "--x": `${x}%`,
                "--y": `${y}%`,
                "--claim": `${up ? x : 100 - x}%`,
                "--gap": `${arrived ? line : 0}px`,
                "--lean": `${lean}rad`,
                "--size": `${diameter(n, most)}px`,
                "--wait": `${i * 80}ms`,
                "--shift": `-${x}%`,
                "--aside": `${step}px`,
                // On paper nothing moves, so there it is always the outcome.
                "--end": `${happened * 100}%`,
                "--end-gap": `${line}px`,
              } as CSSProperties;
              return (
                <div key={low} style={style} className={y > 70 ? css.high : ""}>
                  <span className={`${css.gap ?? ""} ${up ? (css.up ?? "") : (css.down ?? "")}`} aria-hidden="true" />
                  <button {...point(i)} className={css.dot} aria-label={text}>
                    {n}
                  </button>
                  <span className={css.tip} aria-hidden="true">
                    {text}
                  </span>
                </div>
              );
            })}
            <span className={css.top} aria-hidden="true">100%</span>
            <span className={css.bottom} aria-hidden="true">0%</span>
            <span className={css.left} aria-hidden="true">Said 0%</span>
            <span className={css.right} aria-hidden="true">Said 100%</span>
          </div>
          <p className={css.lead}>
            On the dashed line, yes came as often as claimed. Above it, yes came more often than
            claimed, below it less often.{" "}
            {aside.some((step) => step !== 0) && "Dots that would cover each other stand side by side. Their lines start at the claim, and the table has the exact numbers. "}
            {doubts(groups.length, few)}
          </p>
        </>
      )}
      {report && groups.length > 0 && (
        <AsTable
          caption={`Calibration of ${name}`}
          head={["Said", "Forecasts", "On average", "Happened"]}
          rows={report.groups.map(({ low, high, forecasts: n, mean_forecast, share_of_yes }) => ({
            key: String(low),
            cells: [
              `${share(low)} to ${share(high)}`,
              n,
              mean_forecast === null ? "–" : share(mean_forecast),
              share_of_yes === null ? "–" : share(share_of_yes),
            ],
          }))}
        />
      )}
    </section>
  );
}

/** Little data says so in words. */
function doubts(groups: number, few: number): string {
  const chance =
    few === groups
      ? "Every dot stands for a few forecasts only, so chance can put it anywhere."
      : few > 0
        ? `Dots with fewer than ${FEW} forecasts can be far off by chance.`
        : "";
  const alike =
    groups === 1
      ? "So far all its claims are alike, so this says nothing yet about bolder or more careful ones."
      : "";
  return [alike, chance].filter(Boolean).join(" ");
}
