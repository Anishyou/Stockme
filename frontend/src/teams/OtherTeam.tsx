import { useCallback, useEffect, useRef, useState } from "react";
import { messageOf } from "../api/request";
import { listOtherVersions, startRun } from "../api/runs";
import type { OtherVersion, SubjectKind } from "../api/types";
import { useVisits } from "../lib/browser";
import { isMore, usd, usdUp } from "../lib/decimal";
import { withModelNames } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { runLink } from "../run/address";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { Trouble } from "../ui/Trouble";
import { MadeFrom } from "./MadeFrom";
import css from "./OtherTeam.module.css";

/** What it costs, before anybody presses the button */
export function costOf({ estimated_usd: usual, at_most_usd: most, budget_usd: budget }: OtherVersion["estimate"]) {
  if (usual === null || most === null) return "";
  if (!/[1-9]/.test(most)) return "Free, because its models are made up.";
  const about = usd(usual);
  return `It usually costs ${about.startsWith("$") ? `about ${about}` : about}, and at most ${isMore(most, budget) ? usd(budget) : usdUp(most)}.`;
}

/**
 * For the test of an idea both teams have to answer the same. So after a forecast of one, this
 * offers to ask the other, with the same documents. Nothing without a test that is still open.
 */
export function OtherTeam({ run, kind, subject }: { run: number; kind: SubjectKind; subject: number }) {
  const load = useCallback(() => listOtherVersions(run), [run]);
  const { data, error, reload } = useAnswer(load, String(useVisits()));
  if (error && !error.unknownAddress && !data) {
    return <Trouble what="Whether another team can be asked the same" error={error} onRetry={reload} />;
  }
  if (!data?.length) return null;
  return (
    <section aria-label="Ask the other team the same" className={css.card}>
      <div>
        <h2>Ask the other team the same</h2>
        <p className={css.quiet}>
          You are testing an idea. Only questions count that both teams answered after reading the same
          documents. The Lab compares them.
        </p>
      </div>
      <ul>
        {data.map((other) => (
          <li key={other.lineup_id}>
            <Other {...{ other, run, kind, subject }} onNews={reload} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Other({
  other,
  run,
  kind,
  subject,
  onNews,
}: {
  other: OtherVersion;
  run: number;
  kind: SubjectKind;
  subject: number;
  onNews: () => void;
}) {
  const { lineup_id: team, lineup_name: name, run_id: known, can_start: canStart, reason } = other;
  const [sending, setSending] = useState(false);
  const [started, setStarted] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const there = known ?? started;
  const link = useRef<HTMLDivElement>(null);
  // The button that was pressed is gone.
  useEffect(() => {
    if (started !== null) link.current?.querySelector("a")?.focus();
  }, [started]);

  async function start() {
    setSending(true);
    setProblem(null);
    try {
      setStarted((await startRun(kind, subject, team, { ofRun: run }, false)).id);
    } catch (error) {
      setProblem(messageOf(error));
    }
    setSending(false);
    // Also after a failure: the run may be on although its answer got lost.
    onNews();
  }

  return (
    <div className={css.other}>
      <h3>
        Team {team}, <bdi>{name}</bdi>
      </h3>
      <MadeFrom of={other.made_from} team={team} />
      <div role="status" className={css.line}>
        {there !== null && reason ? (
          <p>
            Team {team} has been asked about this too, but that does not count for the test. {sentence(reason)}
          </p>
        ) : there !== null ? (
          <p>Team {team} has been asked the same.</p>
        ) : canStart ? (
          <p>{costOf(other.estimate)}</p>
        ) : (
          <p>Not possible now: {withModelNames(sentence(reason ?? "no reason was given"))}</p>
        )}
      </div>
      {there !== null ? (
        <div ref={link}>
          <ButtonLink look="outline" href={runLink(kind, subject, there)}>
            See the run of team {team}
          </ButtonLink>
        </div>
      ) : (
        canStart && (
          <div>
            <Button idle={sending} onClick={() => void start()}>
              Ask team {team} the same
            </Button>
          </div>
        )
      )}
      {problem && (
        <p role="alert" className={css.problem}>
          {withModelNames(sentence(problem))}
        </p>
      )}
    </div>
  );
}
