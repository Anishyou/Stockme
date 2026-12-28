import type { CSSProperties } from "react";
import type { Forecast, Run } from "../api/types";
import { showWhen } from "../lib/dates";
import { chanceText, percent } from "../lib/decimal";
import { withModelNames } from "../lib/models";
import { ONLY_PRICES, readOnlyPrices } from "../lib/pastPrices";
import { sentence } from "../lib/words";
import { questionLink } from "../prices/address";
import { reportLink } from "../reports/address";
import css from "./Result.module.css";
import { MarketPrice } from "./MarketPrice";
import { SIDES, callOf, chanceOf, sideOf } from "./question";

interface Props {
  run: Run | null;
  forecast: Forecast | null;
  /** Its name, or null as long as it is not known */
  company: string | null;
  index: string;
  /** What was asked about has happened, so nothing is probable any more. */
  over: boolean;
  /** An earlier forecast of the same team counts, and the page of the question shows that one. */
  countsFirst: boolean;
  revealed: boolean;
  /** The market price did not come, and nobody asks for it any more */
  gaveUp: boolean;
}

/** Where a locked forecast stands beside those of others */
export const resultLink = ({ kind, event_id, version }: Run) =>
  (kind === "price" ? questionLink : reportLink)(event_id, version);

/** The locked answer, or in plain words why there is none. */
export function Result({ run, forecast, company, index, over, countsFirst, revealed, gaveUp }: Props) {
  const locked = revealed && forecast !== null;
  const failed = run?.status === "failed";
  // Until there is an answer, or a reason why there is none, this only keeps its place.
  const look = locked ? css.locked : failed ? css.failed : run?.status === "cancelled" ? "" : css.empty;
  return (
    <section
      id="result"
      // Takes the keyboard when a run locks
      tabIndex={-1}
      aria-label="Result"
      className={`${css.result ?? ""} ${look ?? ""}`}
      style={{ "--at": `${forecast ? percent(forecast.median) : 50}%` } as CSSProperties}
    >
      <div className={css.fill} aria-hidden="true" />
      {locked && <strong className={css.number}>{chanceText(forecast.median)}</strong>}
      <div className={css.text}>
        {locked && run ? (
          <Locked
            run={run}
            forecast={forecast}
            company={company}
            index={index}
            over={over}
            countsFirst={countsFirst}
          />
        ) : (
          <Open run={run} />
        )}
      </div>
      {locked && run && (
        <a
          className={css.report}
          href={resultLink(run)}
        >
          See who says what
        </a>
      )}
      {locked && forecast.market && <MarketPrice market={forecast.market} gaveUp={gaveUp} />}
    </section>
  );
}

function Locked({
  run,
  forecast,
  company,
  index,
  over,
  countsFirst,
}: Pick<Props, "company" | "index" | "over" | "countsFirst"> & { run: Run; forecast: Forecast }) {
  const answers = forecast.votes.map((vote) => percent(vote.probability));
  const asked = run.price_question ?? null;
  const range =
    answers.length > 1
      ? `The judges ranged from ${Math.min(...answers)}% to ${Math.max(...answers)}%.`
      : "It is the answer of a single judge.";
  // Before the name is there, the same call without it
  const call = over
    ? run.kind === "price"
      ? "That day is over by now"
      : "The report is out by now"
    : company === null
      ? SIDES[sideOf(forecast.median)]
      : callOf(company, forecast, index, asked);
  return (
    <>
      <p className={css.call}>
        {chanceOf(forecast.question, index, asked)}. {call}.
      </p>
      <p>
        {range} Locked {showWhen(forecast.locked_at)}.
      </p>
      {countsFirst && (
        <p className={css.note}>
          This team had locked a forecast before. Only its first one counts, and the link leads to that one.
        </p>
      )}
      {readOnlyPrices(run.documents) && <p className={css.note}>{ONLY_PRICES}</p>}
      {!forecast.locked_in_time && (
        <p className={css.note}>
          The report time was later corrected to before the lock, so this will not be scored.
        </p>
      )}
    </>
  );
}

function Open({ run }: { run: Run | null }) {
  if (run?.status === "failed") {
    return (
      <>
        <p className={css.headline}>The run failed</p>
        <p>{withModelNames(sentence(run.error ?? "No reason was recorded"))} There is no forecast.</p>
      </>
    );
  }
  if (run?.status === "cancelled") {
    return (
      <>
        <p className={css.headline}>You cancelled this run</p>
        <p>There is no forecast. An unfinished panel is not the team you asked for.</p>
      </>
    );
  }
  return <p>The middle answer lands here once every judge has spoken.</p>;
}
