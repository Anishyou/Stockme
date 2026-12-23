import type { Agent, Estimate as Figures } from "../api/types";
import { usd } from "../lib/decimal";
import css from "./Estimate.module.css";
import { isFake } from "./lineup";

interface Props {
  agents: Agent[];
  figures: Figures | null;
  /** The figures are on their way */
  checking: boolean;
}

/** One line, for next to the start button */
export function costLine({ agents, figures, checking }: Props): string {
  if (agents.every((agent) => isFake(agent.model))) return "Free, with fake agents";
  if (figures?.estimated_usd != null) return `Estimated cost ${usd(figures.estimated_usd)}`;
  return checking ? "Working out the cost" : "The cost is not known";
}

/** What the run will cost, and what that number assumes. */
export function Estimate({ agents, figures, checking }: Props) {
  // Without a price, the warnings say why. Repeating it above them would not help.
  const explained = figures?.estimated_usd === null && figures.warnings.length > 0;
  const fake = agents.filter((agent) => isFake(agent.model)).length;
  return (
    <div className={css.estimate}>
      <p hidden={explained}>
        <strong>{costLine({ agents, figures, checking })}</strong>
        {figures?.at_most_usd != null && fake < agents.length && (
          <>, at most {usd(figures.at_most_usd)}</>
        )}
      </p>
      {fake > 0 && (
        <p>
          {fake === agents.length ? "Fake agents make" : `${fake} of them are fake and make`} their
          answers up. Good for a test, never a forecast.
        </p>
      )}
      {!figures && !checking && fake < agents.length && (
        <p>A run stops at its budget in any case.</p>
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
