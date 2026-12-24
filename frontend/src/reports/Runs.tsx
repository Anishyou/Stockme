import type { EarningsEvent, EventRun } from "../api/types";
import { showMoment } from "../lib/dates";
import { ButtonLink } from "../ui/ButtonLink";
import { runLink } from "./address";
import css from "./Band.module.css";
import { labelOf } from "./versions";

/**
 * What each run is worth here. The API says for which question it was the first to lock. That
 * alone does not mean that it can be scored, so no word here says that it counts.
 */
function worth({ status, version, counts_for: counts }: EventRun): string {
  if (status === "running") return "Running now";
  if (status === "failed") return "Failed, no forecast";
  if (status === "cancelled") return "Cancelled, no forecast";
  if (version === null) return "Locked, but too old to be scored";
  if (counts.length === 2) return "Locked, the first of its lineup";
  if (counts.length === 0) return "Locked, but not the first of its lineup";
  return counts[0] === "eps_beat"
    ? "Locked, the first of its lineup for the earnings"
    : "Locked, the first of its lineup for the first session";
}

interface Props {
  event: EarningsEvent;
  /** Newest first */
  runs: EventRun[];
  out: boolean;
}

export function Runs({ event, runs, out }: Props) {
  return (
    <section aria-label="Runs" className={css.block}>
      <h2>Runs</h2>
      {runs.length === 0 && (
        <p className={css.lead}>
          {out ? "No agents worked on this report." : "No agents have worked on this report yet."}
        </p>
      )}
      <ul className={css.quiet}>
        {runs.map((run) => (
          <li key={run.id} className={css.item}>
            <div>
              <h3>{worth(run)}</h3>
              <p className={css.small}>
                <bdi>{run.lineup_name}</bdi> ({labelOf(run, runs).replace("Lineup", "lineup")}), {showMoment(run.started_at)}
              </p>
            </div>
            <a
              className={css.tall}
              href={runLink(event.id, run.id)}
              aria-label={`Show the run of ${showMoment(run.started_at)}`}
            >
              Show
            </a>
          </li>
        ))}
      </ul>
      {!out && runs.length > 0 && (
        <div>
          <ButtonLink look="outline" href={runLink(event.id)}>
            Prepare another run
          </ButtonLink>
        </div>
      )}
    </section>
  );
}
