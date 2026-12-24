import type { CSSProperties } from "react";
import type { Forecast, Run } from "../api/types";
import { showWhen } from "../lib/dates";
import { percent } from "../lib/decimal";
import { sentence } from "../lib/words";
import css from "./Result.module.css";
import { isFake } from "./lineup";
import { MarketPrice } from "./MarketPrice";
import { likely } from "./question";

interface Props {
  run: Run | null;
  forecast: Forecast | null;
  index: string;
  revealed: boolean;
  /** The market price did not come, and nobody asks for it any more */
  gaveUp: boolean;
}

/** The locked answer, or in plain words why there is none. */
export function Result({ run, forecast, index, revealed, gaveUp }: Props) {
  const locked = revealed && forecast !== null;
  const median = forecast ? percent(forecast.median) : 50;
  return (
    <section
      id="result"
      aria-label="Result"
      className={`${css.result ?? ""} ${locked ? (css.locked ?? "") : ""}`}
      style={{ "--at": `${median}%` } as CSSProperties}
    >
      <div className={css.fill} aria-hidden="true" />
      {locked && <strong className={css.number}>{median}%</strong>}
      <div className={css.text}>
        {locked && run ? <Locked run={run} forecast={forecast} index={index} /> : <Open run={run} />}
      </div>
      {locked && forecast.market && <MarketPrice market={forecast.market} gaveUp={gaveUp} />}
    </section>
  );
}

function Locked({ run, forecast, index }: { run: Run; forecast: Forecast; index: string }) {
  const answers = forecast.votes.map((vote) => percent(vote.probability));
  const target = likely(forecast.question, index, run.price_question ?? null);
  const range =
    answers.length > 1
      ? `The judges ranged from ${Math.min(...answers)}% to ${Math.max(...answers)}%.`
      : "It is the answer of a single judge.";
  return (
    <>
      <p>
        {target}. {range} Locked {showWhen(forecast.locked_at)}.
      </p>
      {!forecast.locked_in_time && (
        <p className={css.note}>
          The report time was later corrected to before the lock, so this will not be scored.
        </p>
      )}
      {run.agents.some((agent) => isFake(agent.model)) && (
        <p className={css.note}>Fake agents made up answers here. This is a test, not a forecast.</p>
      )}
    </>
  );
}

function Open({ run }: { run: Run | null }) {
  if (run?.status === "failed") {
    return (
      <>
        <p className={css.headline}>The run failed</p>
        <p>{sentence(run.error ?? "No reason was recorded")} There is no forecast.</p>
      </>
    );
  }
  if (run?.status === "cancelled") {
    return (
      <>
        <p className={css.headline}>You cancelled this run</p>
        <p>There is no forecast. An unfinished panel is not the lineup you asked for.</p>
      </>
    );
  }
  return <p>The middle answer lands here once every judge has spoken.</p>;
}
