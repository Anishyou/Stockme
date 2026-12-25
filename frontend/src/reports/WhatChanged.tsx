import type { Run, RunAgent } from "../api/types";
import { modelName } from "../lib/models";
import { useShowAll } from "../lib/useShowAll";
import { count, sentence } from "../lib/words";
import { BothReports, ChangeFound, ReportLinks, isMarked } from "../run/Change";
import { changesOf, tallyOf, type Found } from "../run/changes";
import { agentsOf, modelsOf } from "../run/lineup";
import { NOT_BORNE_OUT, droppedBy, leftOutText } from "../run/progress";
import { Button } from "../ui/Button";
import css from "./WhatChanged.module.css";

/** More than this is one click away. */
const FIRST = 5;

/** How the wording of the newest report differs from the one before it, or why nobody knows. */
export function WhatChanged({ run }: { run: Run }) {
  const agents = agentsOf(run.agents, "changes");
  const found = changesOf(agents);
  return (
    <section aria-label="What changed since last quarter" className={css.block}>
      <div className={css.card}>
        <h2>What changed since last quarter</h2>
        {found.length > 0 ? (
          <Changes found={found} run={run} agents={agents} />
        ) : (
          <p className={css.lead}>
            <WhyNothing run={run} agents={agents} />
          </p>
        )}
      </div>
    </section>
  );
}

function Changes({ found, run, agents }: { found: Found[]; run: Run; agents: RunAgent[] }) {
  const { list, shown, isCut, showAll } = useShowAll(found, FIRST);
  const isOne = agents.length === 1;
  const left = leftOutText(agents);
  return (
    <>
      <p className={css.lead}>
        {`${isOne ? "One agent" : `${agents.length} agents`} (${modelsOf(agents).map(modelName).join(", ")}) compared the two newest reports. `}
        Every quote is copied word for word. Better or worse is the {isOne ? "agent's" : "agents'"} opinion.
        {found.some(({ change }) => isMarked(change)) && " Underlined words differ between the two quotes."}
      </p>
      <BothReports documents={run.documents} />
      <p className={css.tally}>{tallyOf(found)}</p>
      <ul ref={list} className={css.list}>
        {shown.map(({ claim, change }, i) => (
          <li key={i}>
            <ChangeFound claim={claim} change={change} documents={run.documents} level="h3" />
          </li>
        ))}
      </ul>
      {isCut && (
        <div>
          <Button look="quiet" onClick={showAll}>
            Show all {found.length} changes
          </Button>
        </div>
      )}
      {left && <p className={css.small}>{left}</p>}
    </>
  );
}

/** Nobody looked, there were no two reports, or nothing was found: each is another answer. */
function WhyNothing({ run, agents }: { run: Run; agents: RunAgent[] }) {
  if (agents.length === 0) return "This team had no agent that compares the company's reports.";
  const reason = agents.find((agent) => agent.reason)?.reason;
  if (reason) return `Nothing was compared. ${sentence(reason)}`;
  const dropped = droppedBy(agents);
  return (
    <>
      {agents.length === 1 ? "The agent" : `The ${agents.length} agents`} compared{" "}
      <ReportLinks documents={run.documents} mark="earlier" /> with{" "}
      <ReportLinks documents={run.documents} mark="newest" />{" "}
      {dropped === 0
        ? "and found no change in what the company says."
        : `and named ${count(dropped, "change")}. The reports do not bear ${dropped === 1 ? "it out, so it is not" : "any of them out, so none is"} shown: ${NOT_BORNE_OUT}.`}
    </>
  );
}
