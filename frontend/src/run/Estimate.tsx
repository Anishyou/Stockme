import type { Agent } from "../api/types";
import { usd, usdUp } from "../lib/decimal";
import css from "./Estimate.module.css";
import { figuresOf, isFree, type Hurdle } from "./hurdle";
import { isFake } from "./lineup";
import { warningsBeside } from "./serviceWords";
import type { DraftCheck } from "./useDraftCheck";

interface Props {
  agents: Agent[];
  check: DraftCheck;
}

/** One line, for next to the start button */
export function costLine({ agents, check }: Props): string | null {
  if (isFree(agents)) return "Free, with fake agents";
  const cost = figuresOf(check)?.estimated_usd;
  if (cost != null) return `Estimated cost ${usd(cost)}`;
  return check.state === "checking" ? "Working out the cost" : null;
}

/** What the run will cost, and what that number assumes. */
export function Estimate({ agents, check, hurdles }: Props & { hurdles: Hurdle[] }) {
  const figures = figuresOf(check);
  const line = costLine({ agents, check });
  const fake = agents.filter((agent) => isFake(agent.model)).length;
  const most = fake < agents.length ? figures?.at_most_usd : null;
  const warnings = figures
    ? warningsBeside(figures, hurdles.map((hurdle) => hurdle.text).join(" "))
    : [];
  return (
    <div className={css.estimate}>
      {line && (
        <p>
          <strong>{line}</strong>
          {most != null && `, at most ${usdUp(most)}`}
        </p>
      )}
      {/* If all of them are fake, the line below the title says so. */}
      {fake > 0 && fake < agents.length && (
        <p>{fake} of them are fake and make their answers up. Good for a test, never a forecast.</p>
      )}
      {warnings.map((warning) => (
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
