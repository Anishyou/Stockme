import type { Forecast, PriceQuestion, PriceResult } from "../api/types";
import { showDay } from "../lib/dates";
import { chanceText, perShare, trimmed } from "../lib/decimal";
import cream from "../reports/Outcome.module.css";
import { callText } from "../reports/words";
import { levelOf } from "../run/question";
import css from "./PriceOutcome.module.css";
import { counted, deed, gapText, wasSplit } from "./words";

interface Props {
  question: PriceQuestion;
  result: PriceResult;
  /** What counts of ours, if anything. Unknown as long as the runs are not there. */
  forecast: Forecast | null | "unknown";
  /** "We", or the name of another team */
  who: string;
}

/** What really happened, and how close the forecast came to it. */
export function PriceOutcome({ question, result, forecast, who }: Props) {
  const gap = gapText(question, result);
  const did = deed(question, result);
  return (
    <section aria-label="What happened" className={cream.outcome}>
      <div className={cream.inside}>
        <div>
          <h2>
            It {did}
            {gap && `, by ${gap}`}
          </h2>
          <dl className={css.prices}>
            <div>
              <dt>Price to beat</dt>
              <dd>{levelOf(question)}</dd>
            </div>
            <div>
              <dt>Close on {showDay(question.day)}</dt>
              <dd>{perShare(result.close, result.currency)}</dd>
            </div>
            {wasSplit(result) && (
              <div>
                <dt>Counted in the shares of {showDay(question.last_close_day)}</dt>
                <dd>{perShare(counted(result), result.currency)}</dd>
              </div>
            )}
          </dl>
          {wasSplit(result) && (
            <p className={cream.text}>
              The shares were split since the question was asked: one has become{" "}
              {trimmed(result.shares)}. So the close is multiplied by that before it is compared.
            </p>
          )}
        </div>
        {forecast !== "unknown" && <Close forecast={forecast} who={who} />}
      </div>
    </section>
  );
}

/** How it ended for the forecast. Who else was how close stands under "Who says what". */
function Close({ forecast, who }: { forecast: Forecast | null; who: string }) {
  const answer = forecast?.scoring?.answer;
  if (!forecast) {
    return (
      <div>
        <h2>There was no forecast</h2>
        <p className={cream.text}>Nobody forecast this, so there is no call of ours to judge.</p>
      </div>
    );
  }
  if (answer == null) {
    return (
      <div>
        <h2>This forecast has no score</h2>
        <p className={cream.text}>
          {forecast.scoring?.not_scored_because === "does_not_match"
            ? "The closing price is in another currency than the forecast."
            : "The result was not there yet when this page looked."}
        </p>
      </div>
    );
  }
  const call = forecast.scoring?.call;
  return (
    <div>
      <h2>
        The answer was {answer ? "yes" : "no"}, {who === "We" ? "we" : who} said {chanceText(forecast.median)}
      </h2>
      <p className={cream.text}>
        {call && <strong>{callText(call, forecast.median)} </strong>}
        One question proves little, so the{" "}
        <a className={css.lab} href="/lab?question=closes_above">
          Lab
        </a>{" "}
        adds them up.
      </p>
    </div>
  );
}
