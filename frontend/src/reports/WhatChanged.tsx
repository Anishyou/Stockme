import type { Run, RunAgent, RunClaim, RunDocument } from "../api/types";
import { useShowAll } from "../lib/useShowAll";
import { sentence } from "../lib/words";
import { ChangeFound, reportOf } from "../run/Change";
import { modelsText } from "../run/group";
import { agentsOf } from "../run/lineup";
import { claimsOf, leftOutText } from "../run/progress";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./WhatChanged.module.css";

/** More than this is one click away. */
const FIRST = 5;

/** How the wording of the newest report differs from the one before it, or why nobody knows. */
export function WhatChanged({ run }: { run: Run }) {
  const agents = agentsOf(run.agents, "changes");
  const claims = claimsOf(agents);
  return (
    <section aria-label="What changed since last quarter" className={css.block}>
      <div className={css.card}>
        <h2>What changed since last quarter</h2>
        {claims.length > 0 ? (
          <Changes claims={claims} documents={run.documents} agents={agents} />
        ) : (
          <p className={css.lead}>{whyNothing(run, agents)}</p>
        )}
        {agents.length > 0 && leftOutText(agents) && <p className={css.small}>{leftOutText(agents)}</p>}
      </div>
    </section>
  );
}

function Changes({
  claims,
  documents,
  agents,
}: {
  claims: RunClaim[];
  documents: RunDocument[];
  agents: RunAgent[];
}) {
  const { list, shown, isCut, showAll } = useShowAll(claims, FIRST);
  const hasTwo = claims.some(({ change }) => change?.before && change.after);
  return (
    <>
      <p className={css.lead}>
        {`Compared by ${agents.length === 1 ? "one agent" : `${agents.length} agents`} on ${modelsText(agents)}. `}
        Every passage stands word for word in its report.
        {hasTwo && " Words that the other passage does not have are underlined."}
      </p>
      <ul ref={list} className={css.list}>
        {shown.map(
          (claim, i) =>
            claim.change && (
              <li key={i}>
                <ChangeFound claim={claim} change={claim.change} documents={documents} level="h3" />
              </li>
            ),
        )}
      </ul>
      {isCut && (
        <div>
          <Button look="quiet" onClick={showAll}>
            Show all {claims.length} changes
          </Button>
        </div>
      )}
    </>
  );
}

/** Nobody looked, there were no two reports, or nothing was found: each is another answer. */
function whyNothing(run: Run, agents: RunAgent[]) {
  if (agents.length === 0) return "This team had no agent that compares the company's reports.";
  const reason = agents.find((agent) => agent.reason)?.reason;
  if (reason) return `Nothing was compared. ${sentence(reason)}`;
  const compared = [reportOf(run.documents, "newest"), reportOf(run.documents, "earlier")].flatMap(
    (report) => report ?? [],
  );
  if (compared.length < 2) return "The agent found no change in what the company says.";
  const [newest, earlier] = compared.map((report) => (
    <ExternalLink key={report.name} address={report.url}>
      {report.title}
    </ExternalLink>
  ));
  return (
    <>
      The agent compared {newest} with {earlier} and named no change that can be shown.
    </>
  );
}
