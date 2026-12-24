import type { PriceQuestion, PriceResult } from "../api/types";
import { showDay, showMoment } from "../lib/dates";
import { perShare, trimmed } from "../lib/decimal";
import { count } from "../lib/words";
import css from "../reports/Band.module.css";
import { nameOf } from "../reports/Collect";
import { Button } from "../ui/Button";
import { wasSplit } from "./words";

interface Props {
  question: PriceQuestion;
  /** Newest first */
  results: PriceResult[];
  /** The day has ended */
  over: boolean;
  onLook: () => void;
}

/** The recorded close, where it comes from, and what it was before each correction. */
export function PriceResults({ question, results: [current, ...before], over, onLook }: Props) {
  return (
    <section aria-label="Result" className={css.block}>
      <h2>Result</h2>
      <div className={css.item}>
        <div>
          <h3>Closing price of {showDay(question.day)}</h3>
          {current ? (
            <Entry result={current} />
          ) : (
            <p className={css.lead}>
              {over
                ? "Not known yet. The service looks for it every hour."
                : `It comes by itself after the close, at ${showMoment(question.closes_at)}. Nobody types it in.`}
            </p>
          )}
          {before.length > 0 && (
            <details>
              <summary>Corrected {before.length === 1 ? "once" : count(before.length, "time")}</summary>
              <ol className={css.history}>
                {before.map((result) => (
                  <li key={result.id}>
                    <Entry result={result} />
                  </li>
                ))}
              </ol>
            </details>
          )}
        </div>
        {over && <Button onClick={onLook}>Look again</Button>}
      </div>
    </section>
  );
}

function Entry({ result }: { result: PriceResult }) {
  return (
    <>
      <p className={css.fact}>
        {perShare(result.close, result.currency)}
        {wasSplit(result) && `, and one share has become ${trimmed(result.shares)} since`}
      </p>
      {result.reason && (
        <p className={css.fact}>
          Corrected, because: <bdi>{result.reason}</bdi>
        </p>
      )}
      <p className={css.small}>
        Source: {nameOf(result.source).replace(/ \(.*\)$/, "")}, recorded {showMoment(result.recorded_at)}
      </p>
    </>
  );
}
