import type { ScoredVersion } from "../api/types";
import { AsTable } from "./AsTable";
import css from "./LeftOut.module.css";
import { REASONS, leftOut, type Named } from "./words";

interface Props {
  versions: ScoredVersion[];
  names: Map<string, Named>;
}

/** Every locked forecast is scored or stands here with its reason, so nothing gets lost. */
export function LeftOut({ versions, names }: Props) {
  const scored = versions.reduce((sum, version) => sum + version.events, 0);
  return (
    <section id="left-out" tabIndex={-1} aria-labelledby="left-out-title" className={css.section}>
      <div>
        <h2 id="left-out-title">What the scores leave out</h2>
        <p className={css.lead}>
          Every locked forecast of all versions is either scored or counted here once.
        </p>
      </div>
      <dl>
        <div className={css.scored}>
          <dt>Scored</dt>
          <dd>{scored}</dd>
        </div>
        {REASONS.map(({ key, name, why }) => {
          const n = leftOut(versions, key);
          const alarm = key === "result_missing" && n > 0;
          return (
            <div key={key} className={alarm ? css.alarm : ""}>
              <dt>
                {alarm && <span aria-hidden="true">!</span>}
                {name}
                <span className={css.why}>{why}</span>
              </dt>
              <dd>{n}</dd>
            </div>
          );
        })}
      </dl>
      <AsTable
        caption="Scored and left out forecasts of each version"
        summary="Read it for each version"
        head={["Version", "Scored", ...REASONS.map((reason) => reason.name)]}
        rows={versions.map((version) => ({
          key: version.version,
          cells: [
            <bdi key="name">{names.get(version.version)?.full}</bdi>,
            version.events,
            ...REASONS.map(({ key }) => version.left_out[key]),
          ],
        }))}
      />
    </section>
  );
}
