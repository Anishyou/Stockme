import type { EventRun, SubjectKind } from "../api/types";
import { showMoment } from "../lib/dates";
import { MadeFromFold } from "../teams/MadeFrom";
import { ButtonLink } from "../ui/ButtonLink";
import { TestMark } from "../ui/TestBand";
import { runLink } from "../run/address";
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
  if (counts.length === 2 || counts[0] === "closes_above") return "Locked, the first of its team";
  if (counts.length === 0) return "Locked, but not the first of its team";
  return counts[0] === "eps_beat"
    ? "Locked, the first of its team for the earnings"
    : "Locked, the first of its team for the first session";
}

interface Props {
  kind: SubjectKind;
  /** Of the report or the price question */
  id: number;
  /** Newest first */
  runs: EventRun[];
  /** It can no longer be forecast */
  out: boolean;
}

export function Runs({ kind, id, runs, out }: Props) {
  const what = kind === "price" ? "question" : "report";
  return (
    <section aria-label="Earlier runs" className={css.block}>
      <h2>Earlier runs</h2>
      {runs.length === 0 && (
        <p className={css.lead}>
          {out ? `No agents worked on this ${what}.` : `No agents have worked on this ${what} yet.`}
        </p>
      )}
      <ul>
        {runs.map((run) => (
          <li key={run.id} className={css.item}>
            <div>
              <h3>{worth(run)}</h3>
              <p className={css.small}>
                <bdi>{run.lineup_name}</bdi> ({labelOf(run, runs).replace("Team", "team")}), {showMoment(run.started_at)}
                {run.by_itself && ", started by itself"}{" "}
                {run.made_up && <TestMark />}
              </p>
              <MadeFromFold of={run.made_from} team={run.lineup_id} />
            </div>
            <a
              className={css.tall}
              href={runLink(kind, id, run.id)}
              aria-label={`Show the run of ${showMoment(run.started_at)}`}
            >
              Show
            </a>
          </li>
        ))}
      </ul>
      {!out && runs.length > 0 && (
        <div>
          <ButtonLink look="outline" href={runLink(kind, id)}>
            Prepare another run
          </ButtonLink>
        </div>
      )}
    </section>
  );
}
