import type { Question, Run, RunAgent } from "../api/types";
import { showDate } from "../lib/dates";
import { percent, usd } from "../lib/decimal";
import { useShowAll } from "../lib/useShowAll";
import { titleOf } from "../lib/pastPrices";
import { sentence } from "../lib/words";
import { modelName } from "../lib/models";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import { BothReports, ChangeFound } from "./Change";
import { changesOf } from "./changes";
import css from "./Findings.module.css";
import { isFake } from "./lineup";
import { groupState, leftOutText } from "./progress";

const FIRST = 10;

/** What each agent of a step said, with the source of every claim. */
export function Findings({
  agents,
  run,
  revealed,
}: {
  agents: RunAgent[];
  run: Run;
  revealed: boolean;
}) {
  const { list, shown, isCut, showAll } = useShowAll(agents, FIRST);
  return (
    <div className={css.findings}>
      {changesOf(agents).length > 0 && <BothReports documents={run.documents} />}
      <ul ref={list} className={css.agents}>
        {shown.map((agent, i) => (
          <li key={agent.position}>
            <p className={css.agent}>
              <strong>{agents.length > 1 ? `Agent ${i + 1}` : "Agent"}</strong> <bdi title={agent.model}>{modelName(agent.model)}</bdi>,{" "}
              {groupState([agent]).text.toLowerCase()}
              {agent.calls > 0 && `, ${isFake(agent.model) ? "free" : usd(agent.cost_usd)}`}
            </p>
            {agent.role === "judge" ? (
              <Verdict agent={agent} run={run} revealed={revealed} />
            ) : agent.role === "changes" ? (
              <Changes agent={agent} run={run} />
            ) : (
              <Claims agent={agent} run={run} />
            )}
          </li>
        ))}
      </ul>
      {isCut && (
        <Button
          look="quiet"
          onClick={showAll}
        >
          Show all {agents.length}
        </Button>
      )}
    </div>
  );
}

function Claims({ agent, run }: { agent: RunAgent; run: Run }) {
  return (
    <>
      <ul className={css.claims}>
        {agent.claims.map((claim, i) => {
          const source = run.documents.find((document) => document.name === claim.document);
          return (
            <li key={i}>
              <bdi>{claim.text}</bdi>
              {source && (
                <span className={css.source}>
                  Source: <ExternalLink address={source.url}>{titleOf(source)}</ExternalLink>,{" "}
                  {showDate(source.published_at)}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {leftOutText([agent]) && <p className={css.source}>{leftOutText([agent])}</p>}
    </>
  );
}

function Changes({ agent, run }: { agent: RunAgent; run: Run }) {
  const left = leftOutText([agent]);
  return (
    <>
      <ul className={css.claims}>
        {changesOf([agent]).map(({ claim, change }, i) => (
          <li key={i}>
            <ChangeFound claim={claim} change={change} documents={run.documents} level="p" />
          </li>
        ))}
      </ul>
      {agent.reason && <p className={css.source}>Nothing was compared. {sentence(agent.reason)}</p>}
      {left && <p className={css.source}>{left}</p>}
    </>
  );
}

const TO: Record<Question, string> = {
  eps_beat: "to beat the estimate",
  beats_index: "to beat the index",
  closes_above: "to close above the price asked about",
};

/** A reason can name the number, so it waits for the lock as well. */
function Verdict({ agent, run, revealed }: { agent: RunAgent; run: Run; revealed: boolean }) {
  if (run.status === "failed" || run.status === "cancelled") {
    return (
      agent.state === "done" && (
        <p className={css.source}>The run never locked, so what this judge said does not count.</p>
      )
    );
  }
  if (!revealed) {
    return <p className={css.source}>What this judge says stays hidden until the lock.</p>;
  }
  const answers = run.forecasts.flatMap((forecast) => {
    const vote = forecast.votes.find((v) => v.agent === agent.position);
    return vote ? `${percent(vote.probability)}% ${TO[forecast.question]}` : [];
  });
  return (
    <div className={css.claims}>
      <div>
        <strong>{answers.join(", ")}</strong>
        {agent.reason && <bdi className={css.reason}>{agent.reason}</bdi>}
      </div>
    </div>
  );
}
