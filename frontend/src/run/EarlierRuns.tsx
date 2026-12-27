import type { EventRun, RunStatus } from "../api/types";
import { showMoment } from "../lib/dates";
import { usd } from "../lib/decimal";
import { labelOf } from "../reports/versions";
import { MadeFromFold } from "../teams/MadeFrom";
import { Button } from "../ui/Button";
import { TestMark } from "../ui/TestBand";
import css from "./EarlierRuns.module.css";

const STATUS: Record<RunStatus, string> = {
  running: "Running now",
  done: "Locked",
  failed: "Failed",
  cancelled: "Cancelled",
};

interface Props {
  /** Empty if there are none, or if this server has no such list */
  runs: EventRun[];
  /** The run on the screen */
  shown: number | null;
  disabled: boolean;
  onOpen: (run: number) => void;
}

/** The runs about one report or question, newest first. */
export function EarlierRuns({ runs, shown, disabled, onOpen }: Props) {
  if (runs.length === 0) return null;
  return (
    <section aria-label="Earlier runs" className={css.runs}>
      <h2>Earlier runs</h2>
      <ul>
        {runs.map((run) => (
          <li key={run.id}>
            <div>
              {STATUS[run.status]}, {showMoment(run.started_at)} {run.made_up && <TestMark />}
              <span className={css.name}>
                <bdi>{run.lineup_name}</bdi> ({labelOf(run, runs).replace("Team", "team")}), {usd(run.spent_usd)}
              </span>
              <MadeFromFold of={run.made_from} team={run.lineup_id} />
            </div>
            {run.id === shown ? (
              <span className={css.shown}>On screen</span>
            ) : (
              <Button
                look="quiet"
                disabled={disabled}
                aria-label={`Show the run of ${showMoment(run.started_at)}`}
                onClick={() => {
                  onOpen(run.id);
                }}
              >
                Show
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
