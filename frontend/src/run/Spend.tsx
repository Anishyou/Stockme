import type { Run } from "../api/types";
import { share, usd } from "../lib/decimal";
import { Short } from "../ui/Short";
import css from "./Spend.module.css";

/** What the run on the screen has spent of its budget. */
export function Spend({ run }: { run: Run }) {
  return (
    <div className={css.spend}>
      <span className={css.text}>
        <Short short={`This run ${usd(run.spent_usd)} / ${usd(run.budget_usd)}`}>
          {`This run: ${usd(run.spent_usd)} of at most ${usd(run.budget_usd)}`}
        </Short>
      </span>
      <span className={css.bar} aria-hidden="true">
        <span style={{ transform: `scaleX(${share(run.spent_usd, run.budget_usd)})` }} />
      </span>
    </div>
  );
}
