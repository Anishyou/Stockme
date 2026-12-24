import { useState } from "react";
import type { Role, Run } from "../api/types";
import { useInView } from "../lib/browser";
import { showDate } from "../lib/dates";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./Arguments.module.css";
import { Findings } from "../run/Findings";
import { ANALYSTS, DEBATERS, NAMES, agentsOf, type Debater } from "../run/lineup";
import { claimsOf, claimsText } from "../run/progress";

/** More than this is a list, not an argument. The rest is one click away. */
const FIRST = 5;

/** Why it could beat and why not, and what the analysts and the judges said. */
export function Arguments({ run }: { run: Run }) {
  const [ref, inView] = useInView(0.15);
  const [seen, setSeen] = useState(false);
  if (inView && !seen) setSeen(true);
  return (
    <section ref={ref} aria-label="Arguments" className={css.arguments}>
      <div className={css.inside}>
        <div className={`${css.sides ?? ""} ${seen ? (css.seen ?? "") : ""}`}>
          {DEBATERS.map((role) => (
            <Side key={role} role={role} run={run} />
          ))}
        </div>
        <div className={css.rest}>
          {ANALYSTS.filter((role) => agentsOf(run.agents, role).length > 0).map((role) => (
            <Behind key={role} role={role} run={run} about={claimsText(agentsOf(run.agents, role))} />
          ))}
          <Behind
            role="judge"
            run={run}
            about={`Why ${agentsOf(run.agents, "judge").length === 1 ? "the one judge" : "each of them"} decided so`}
          />
        </div>
      </div>
    </section>
  );
}

function Side({ role, run }: { role: Debater; run: Run }) {
  const [all, setAll] = useState(false);
  const agents = agentsOf(run.agents, role);
  const claims = claimsOf(agents);
  const shown = all ? claims : claims.slice(0, FIRST);
  return (
    <div className={`${css.side ?? ""} ${css[role] ?? ""}`}>
      <h2>{NAMES[role]}</h2>
      {agents.length === 0 && <p className={css.none}>This lineup had no {role}.</p>}
      {agents.length > 0 && claims.length === 0 && (
        <p className={css.none}>Found nothing it could back with a source.</p>
      )}
      <ul>
        {shown.map((claim, i) => {
          const source = run.documents.find((document) => document.name === claim.document);
          return (
            <li key={i} style={{ animationDelay: `${Math.min(i, FIRST) * 220}ms` }}>
              <bdi className={css.claim}>{claim.text}</bdi>
              {source && (
                <span className={css.source}>
                  Source: <ExternalLink address={source.url}>{source.title}</ExternalLink>,{" "}
                  {showDate(source.published_at)}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {claims.length > shown.length && (
        <div>
          <Button
            look="quiet"
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {count(claims.length, "argument")}
          </Button>
        </div>
      )}
    </div>
  );
}

/** What one step of the run said. Closed at first, because bull and bear sum it up. */
function Behind({ role, run, about }: { role: Role; run: Run; about: string }) {
  return (
    <details>
      <summary>
        <strong>{NAMES[role]}</strong> {about}
      </summary>
      <Findings agents={agentsOf(run.agents, role)} run={run} revealed />
    </details>
  );
}
