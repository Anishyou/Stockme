import type { Agent } from "../api/types";
import { isMore, usd, usdUp } from "../lib/decimal";
import css from "./Estimate.module.css";
import { isFree } from "./hurdle";
import { isFake } from "./lineup";
import type { DraftCheck } from "./useDraftCheck";

interface Props {
  agents: Agent[];
  check: DraftCheck;
}

const figuresOf = (check: DraftCheck) =>
  check.state === "checked" || check.state === "failed" ? check.estimate : null;

/** One line, for next to the start button */
export function costLine({ agents, check }: Props): string | null {
  if (isFree(agents)) return "Free, with fake agents";
  const cost = figuresOf(check)?.estimated_usd;
  if (cost != null) return `Estimated cost ${usd(cost)}`;
  return check.state === "checking" ? "Working out the cost" : null;
}

/** What the run will cost, and what that number assumes. */
export function Estimate({ agents, check }: Props) {
  const figures = figuresOf(check);
  const line = costLine({ agents, check });
  const fake = agents.filter((agent) => isFake(agent.model)).length;
  const most = fake < agents.length ? figures?.at_most_usd : null;
  return (
    <div className={css.estimate}>
      {line && (
        <p>
          <strong>{line}</strong>
          {figures && most != null && (
            <>
              , at most {usdUp(most)}
              {isMore(most, figures.budget_usd) &&
                `. The run stops at its budget of ${usd(figures.budget_usd)}.`}
            </>
          )}
        </p>
      )}
      {fake > 0 && (
        <p>
          {fake === agents.length ? "Fake agents make" : `${fake} of them are fake and make`} their
          answers up. Good for a test, never a forecast.
        </p>
      )}
      {figures?.warnings.map((warning) => (
        <p key={warning} className={css.warning}>
          {warning}
        </p>
      ))}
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
