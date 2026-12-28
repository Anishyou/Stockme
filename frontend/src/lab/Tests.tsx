import { useEffect, useMemo, useRef, useState } from "react";
import { decideTest, showTests, type Topic } from "../api/lab";
import { messageOf } from "../api/request";
import type { IdeaTest, VersionDecision } from "../api/types";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { count, sentence } from "../lib/words";
import { MadeFrom } from "../teams/MadeFrom";
import { Button } from "../ui/Button";
import { State, type Tone } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { things, type Terms } from "./terms";
import css from "./Tests.module.css";
import { ENOUGH, because, caution, isDecided, isSame, needed, range, size } from "./words";

/** The new teams that were made from ideas, each against its old team. Nothing without any. */
export function Tests({ topic, terms }: { topic: Topic; terms: Terms }) {
  const { question, horizon, level } = topic;
  const load = useMemo(() => () => showTests({ question, horizon, level }), [question, horizon, level]);
  const { data, error, reload } = useAnswer(load, String(useVisits()));
  // A test that was just kept or dropped stays under the eyes. The next visit sorts it.
  const [order, setOrder] = useState<number[]>([]);
  const fresh = (data?.tests ?? []).flatMap(({ lineup_id: id }) => (order.includes(id) ? [] : [id]));
  if (fresh.length > 0) setOrder([...fresh, ...order]);
  const tests = [...(data?.tests ?? [])].sort(
    (a, b) => order.indexOf(a.lineup_id) - order.indexOf(b.lineup_id),
  );
  if (error?.unknownAddress || (!data && !error) || data?.tests.length === 0) return null;
  return (
    <section aria-labelledby="tests" className={css.section}>
      <div>
        <h2 id="tests">Tests of ideas</h2>
        <p className={css.lead}>
          Each new team against the one that it was made from, for the question chosen at the top of this
          page. Only {terms.thing}s count that both answered after the new team was saved, with the same
          documents.
        </p>
        <p className={css.lead}>
          “Keep” and “Drop” end the test: the app no longer offers to ask both teams. Nothing else
          changes, and you can undo it. Change the team you rely on only between two seasons.
        </p>
      </div>
      {error && <Trouble what="The tests" error={error} old={data !== null} onRetry={reload} />}
      {data && (
        <ul className={css.list}>
          {tests.map((test) => (
            <li key={test.lineup_id}>
              <One test={test} terms={terms} onNews={reload} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const DECIDED: Record<Exclude<VersionDecision, "open">, string> = { keep: "Kept", drop: "Dropped" };

function One({ test, terms, onNews }: { test: IdeaTest; terms: Terms; onNews: () => void }) {
  const { lineup_id: team, made_from: madeFrom, decision, waiting, left_out: leftOut } = test;
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const buttons = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  // The button that was pressed goes away.
  useEffect(() => {
    if (pressed.current) buttons.current?.querySelector("button")?.focus();
    pressed.current = false;
  }, [decision]);

  async function decide(next: VersionDecision) {
    setSending(true);
    setProblem(null);
    try {
      await decideTest(team, next);
      pressed.current = true;
      onNews();
    } catch (error) {
      setProblem(messageOf(error));
    }
    setSending(false);
  }

  const { tone, word, text } = foundBy(test, terms);
  const both = test.comparison.shared_events;
  const name = `team ${team}`;
  return (
    <article aria-label={`Team ${team} against team ${madeFrom.lineup_id}`} className={`${css.test ?? ""} ${decision === "open" ? "" : (css.ended ?? "")}`}>
      <div className={css.title}>
        <h3>
          Team {team} against team {madeFrom.lineup_id}
        </h3>
        {tone ? <State tone={tone}>{word}</State> : <span className={css.open}>{word}</span>}
        {test.made_up && <TestMark />}
        <span role="status">{decision !== "open" && <strong>{DECIDED[decision]}</strong>}</span>
      </div>
      <MadeFrom of={madeFrom} team={team} />
      <p className={css.small}>
        You expected: <q>{madeFrom.expected_effect}</q>
      </p>
      <p>
        <strong>
          {both === 0 ? `No ${terms.thing} yet` : `${things(both, terms)} so far`} that both answered.
        </strong>{" "}
        {text}
        {waiting > 0 &&
          ` ${count(waiting, `more ${terms.thing}`)} ${waiting === 1 ? "waits for its" : "wait for their"} result.`}
      </p>
      {leftOut.length > 0 && (
        <ul className={css.small}>
          {leftOut.map(({ events, text: why }) => (
            <li key={why}>
              {things(events, terms)} left out: {sentence(why)}
            </li>
          ))}
        </ul>
      )}
      <div ref={buttons} className={css.buttons}>
        {decision === "open" ? (
          <>
            <Button idle={sending} aria-label={`Keep ${name}`} onClick={() => void decide("keep")}>
              Keep
            </Button>
            <Button idle={sending} aria-label={`Drop ${name}`} onClick={() => void decide("drop")}>
              Drop
            </Button>
          </>
        ) : (
          <Button
            look="quiet"
            idle={sending}
            aria-label={`Undo for ${name}`}
            onClick={() => void decide("open")}
          >
            Undo
          </Button>
        )}
      </div>
      {test.starts_by_itself && (
        <p className={css.small}>
          {decision === "drop"
            ? "You dropped this team, but it still starts by itself until you switch it off."
            : "This team starts by itself. “Drop” does not switch that off."}{" "}
          <a href="/by-itself">Go to By itself</a>
        </p>
      )}
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(problem)}
        </p>
      )}
    </article>
  );
}

interface Finding {
  /** Null if there is nothing that a colour could stand for */
  tone: Tone | null;
  word: string;
  text: string;
}

/** What came of a test so far, from the same comparison as between any two versions. */
export function foundBy({ comparison, further_results: further }: IdeaTest, terms: Terms): Finding {
  const { verdict, mean_difference: mean, interval, shared_events: both } = comparison;
  const open = { tone: null, word: "Cannot be told yet" };
  if (verdict === "not_enough_data" || mean === null) {
    const why = both > 0 && both >= ENOUGH ? sentence(because(comparison.no_interval_because ?? "", terms)) : "";
    const more = further?.more ?? Math.max(0, ENOUGH - both);
    const least = more > 0 ? `It takes at least ${count(more, "more", "more")} to tell whether it helped.` : "";
    return { ...open, text: [why, least].filter(Boolean).join(" ") };
  }
  if (!isDecided(verdict)) {
    if (interval && isSame(interval)) return { ...open, text: "Both had the same error each time." };
    const far = `So far the new team has the ${mean < 0 ? "lower" : "higher"} error, by ${size(mean)}, but chance can explain that.`;
    return { ...open, text: `${far}${further?.more ? ` ${needed(further.more, terms)}` : ""}` };
  }
  const helped = verdict === "first_better";
  return {
    tone: helped ? "good" : "bad",
    word: helped ? "It helped" : "It did not help",
    text: [
      `The new team was ${helped ? "closer to" : "further from"} what happened: its error is ${helped ? "lower" : "higher"} by ${size(mean)}. Chance alone would hardly explain that${interval ? `: the 95% range is ${range(interval)}` : ""}.`,
      caution(both, terms),
    ]
      .filter(Boolean)
      .join(" "),
  };
}
