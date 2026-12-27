import type { MadeFrom as Made } from "../api/types";
import { whoFor } from "../lookback/words";
import css from "./MadeFrom.module.css";

/**
 * Where a team comes from and what the owner tells it, word for word. It stands wherever a team
 * is shown, because its agents alone look like those of the old one. Nothing for any other team.
 */
export function MadeFrom({ of, team }: { of: Made | null | undefined; team: number }) {
  if (!of) return null;
  const newest = of.instructions.at(-1);
  const earlier = of.instructions.slice(0, -1);
  if (!newest) return null;
  return (
    <div className={css.made} role="group" aria-label={`Where team ${team} comes from`}>
      <p>
        <strong>
          Team {team} is team {of.lineup_id} with an instruction of yours
        </strong>{" "}
        for {whoFor(newest.agent)}:
      </p>
      <p>
        <q>{newest.text}</q>
      </p>
      {earlier.length > 0 && (
        <>
          <p>It keeps what team {of.lineup_id} was told already:</p>
          <ul>
            {earlier.map(({ agent, text }, i) => (
              <li key={i}>
                For {whoFor(agent)}: <q>{text}</q>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** The same for a row of a list, which has no room for all of it at once */
export function MadeFromFold(props: { of: Made | null | undefined; team: number }) {
  if (!props.of) return null;
  return (
    <details className={css.fold}>
      <summary>
        With an instruction of yours<span className="unseen"> for team {props.team}</span>
      </summary>
      <MadeFrom {...props} />
    </details>
  );
}
