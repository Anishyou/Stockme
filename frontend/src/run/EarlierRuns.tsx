import { useCallback } from "react";
import { listRuns } from "../api/runs";
import type { RunStatus } from "../api/types";
import { showMoment } from "../lib/dates";
import { usd } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { Button } from "../ui/Button";
import css from "./EarlierRuns.module.css";

const STATUS: Record<RunStatus, string> = {
  running: "Running now",
  done: "Locked",
  failed: "Failed",
  cancelled: "Cancelled",
};

interface Props {
  event: number;
  /** The run on the screen */
  shown: number | null;
  /** Changes when a run starts or ends, so that the list is loaded again */
  version: string;
  onOpen: (run: number) => void;
}

/** The runs of an event. Left out if this server has no such list. */
export function EarlierRuns({ event, shown, version, onOpen }: Props) {
  const load = useCallback(() => listRuns(event), [event]);
  const { data: runs } = useAnswer(load, version);
  if (!runs || runs.length === 0) return null;
  return (
    <section aria-label="Runs of this event" className={css.runs}>
      <h2>Runs of this event</h2>
      <ul>
        {runs.map((run) => (
          <li key={run.id}>
            <span>
              {STATUS[run.status]}, {showMoment(run.started_at)}
              <span className={css.name}>
                {run.lineup_name}, {usd(run.spent_usd)}
              </span>
            </span>
            {run.id === shown ? (
              <span className={css.shown}>On screen</span>
            ) : (
              <Button
                look="quiet"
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
