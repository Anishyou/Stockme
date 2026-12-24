import type { Agent, Estimate as Figures } from "../api/types";
import { isMore, usd, usdUp } from "../lib/decimal";
import css from "./Estimate.module.css";
import { figuresOf, isFree, warningsOf } from "./hurdle";
import { isFake } from "./lineup";
import type { DraftCheck } from "./useDraftCheck";

interface Props {
  agents: Agent[];
  check: DraftCheck;
  /** Whether the run would be scored */
  counting?: string | null;
}

/** One line, for next to the start button */
export function costLine({ agents, check }: Props): string | null {
  if (isFree(agents)) return "Free, with fake agents";
  const cost = figuresOf(check)?.estimated_usd;
  if (cost != null) return `Estimated cost ${usd(cost)}`;
  return check.state === "checking" ? "Working out the cost" : null;
}

/** The run stops at its own budget, however much its agents could write. */
function mostly({ at_most_usd: most, budget_usd: budget }: Figures): string {
  if (most === null) return "";
  return isMore(most, budget)
    ? `, at most ${usd(budget)}, then the run stops`
    : `, at most ${usdUp(most)}`;
}

/** What the run will cost, and what that number assumes. */
export function Estimate({ agents, check, counting }: Props) {
  const figures = figuresOf(check);
  const line = costLine({ agents, check });
  const fake = agents.filter((agent) => isFake(agent.model)).length;
  return (
    <div className={css.estimate}>
      {line && (
        <p>
          <strong>{line}</strong>
          {fake < agents.length && figures && mostly(figures)}
        </p>
      )}
      {/* If all of them are fake, the line below the title says so. */}
      {fake > 0 && fake < agents.length && (
        <p>{fake} of them are fake and make their answers up. Good for a test, never a forecast.</p>
      )}
      {warningsOf(check).map((warning) => (
        <p key={warning} className={css.warning}>
          {warning}
        </p>
      ))}
      {counting && <p>{counting}</p>}
      {figures && figures.assumptions.length > 0 && (
        <details>
          <summary>What this assumes</summary>
          <ul>
            {figures.assumptions.map((assumption) => (
              <li key={assumption}>{assumption}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
