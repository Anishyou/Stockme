import type { EventRun, RunStatus, SubjectKind } from "../api/types";
import { showMoment } from "../lib/dates";
import { usd } from "../lib/decimal";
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
  kind: SubjectKind;
  /** Empty if there are none, or if this server has no such list */
  runs: EventRun[];
  /** The run on the screen */
  shown: number | null;
  disabled: boolean;
  onOpen: (run: number) => void;
}

/** The runs about one report or question, newest first. */
export function EarlierRuns({ kind, runs, shown, disabled, onOpen }: Props) {
  if (runs.length === 0) return null;
  const title = kind === "price" ? "Runs of this question" : "Runs of this event";
  return (
    <section aria-label={title} className={css.runs}>
      <h2>{title}</h2>
      <ul>
        {runs.map((run) => (
          <li key={run.id}>
            <span>
              {STATUS[run.status]}, {showMoment(run.started_at)} {run.made_up && <TestMark />}
              <span className={css.name}>
                {run.lineup_name}, {usd(run.spent_usd)}
              </span>
            </span>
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
