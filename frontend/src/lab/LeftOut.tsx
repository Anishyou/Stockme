import type { ScoredVersion } from "../api/types";
import { AsTable } from "./AsTable";
import { COMES, type Arrival } from "../prices/arrival";
import css from "./LeftOut.module.css";
import type { Terms } from "./terms";
import { forecasts, leftOut, uncompared, type Named } from "./words";

interface Props {
  versions: ScoredVersion[];
  names: Map<string, Named>;
  terms: Terms;
  /** How closing prices get here */
  arrival: Arrival;
}

/** Every locked forecast is scored or stands here with its reason, so nothing gets lost. */
export function LeftOut({ versions, names, terms, arrival }: Props) {
  const scored = versions.reduce((sum, version) => sum + version.events, 0);
  const extra = uncompared(versions);
  // Before the first score, a list of zeros would only look like something went wrong.
  const reasons = terms.reasons.filter(({ key }) => scored > 0 || leftOut(versions, key) > 0);
  return (
    <section id="left-out" tabIndex={-1} aria-labelledby="left-out-title" className={css.section}>
      <div>
        <h2 id="left-out-title">What the scores leave out</h2>
        <p className={css.lead}>
          {scored > 0
            ? "Every locked forecast of all versions is either scored or counted here once."
            : "Every locked forecast of all versions is counted here once."}
        </p>
      </div>
      <dl>
        {scored > 0 && (
          <div className={css.scored}>
            <dt>Scored</dt>
            <dd>{scored}</dd>
          </div>
        )}
        {reasons.map(({ key, name, why }) => {
          const n = leftOut(versions, key);
          // Nobody types a closing price in, so there is nothing to do about it here.
          const alarm = !terms.isPrice && key === "result_missing" && n > 0;
          return (
            <div key={key} className={alarm ? css.alarm : ""}>
              <dt>
                {alarm && <span aria-hidden="true">!</span>}
                {name}
                <span className={css.why}>
                  {why}
                  {terms.isPrice && key === "result_missing" && ` It ${COMES[arrival]}.`}
                </span>
              </dt>
              <dd>{n}</dd>
            </div>
          );
        })}
      </dl>
      {extra.length > 0 && (
        <div className={css.extra}>
          <h3>Scored, but not compared with {terms.base}</h3>
          <ul>
            {extra.map(({ n, why }) => (
              <li key={why}>
                <strong>{forecasts(n)}</strong> {why}.
              </li>
            ))}
          </ul>
          <p>
            Such a forecast keeps its score, and it can be compared with other versions that locked
            under the same conditions.
          </p>
        </div>
      )}
      <AsTable
        caption="Scored and left out forecasts of each version"
        summary="Read it for each version"
        head={["Version", ...(scored > 0 ? ["Scored"] : []), ...reasons.map((reason) => reason.name)]}
        rows={versions.map((version) => ({
          key: version.version,
          cells: [
            <bdi key="name">{names.get(version.version)?.full}</bdi>,
            ...(scored > 0 ? [version.events] : []),
            ...reasons.map(({ key }) => version.left_out[key]),
          ],
        }))}
      />
    </section>
  );
}
