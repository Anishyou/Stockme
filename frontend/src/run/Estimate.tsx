import type { Agent, Estimate as Figures } from "../api/types";
import { isMore, usd, usdUp } from "../lib/decimal";
import { withModelNames } from "../lib/models";
import { count } from "../lib/words";
import css from "./Estimate.module.css";
import { figuresOf, isFree } from "./hurdle";
import type { DraftCheck } from "./useDraftCheck";

interface Props {
  agents: Agent[];
  check: DraftCheck;
}

/** "11 agents, about $0.31." */
export function costLine({ agents, check }: Props): string {
  const team = count(agents.length, "agent");
  if (isFree(agents)) return `${team}, free.`;
  const cost = figuresOf(check)?.estimated_usd;
  if (cost != null) {
    const price = usd(cost);
    return `${team}, ${price.startsWith("$") ? `about ${price}` : price}.`;
  }
  return check.state === "checking" ? `${team}. Working out the cost.` : `${team}.`;
}

/** The run stops at its own budget, however much its agents could write. */
export function mostly({ at_most_usd: most, budget_usd: budget }: Figures): string {
  if (most === null) return "";
  return isMore(most, budget)
    ? `At most it costs ${usd(budget)}, then the run stops.`
    : `At most it costs ${usdUp(most)}.`;
}

/** The most that a run can cost, and what its estimate assumes. */
export function Estimate({ agents, check }: Props) {
  const figures = figuresOf(check);
  if (!figures) return null;
  const most = isFree(agents) ? "" : mostly(figures);
  return (
    <>
      {most && <p>{most}</p>}
      {figures.assumptions.length > 0 && (
        <div className={css.assumed}>
          <p>The estimate assumes:</p>
          <ul>
            {figures.assumptions.map((assumption) => (
              <li key={assumption}>{withModelNames(assumption)}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
