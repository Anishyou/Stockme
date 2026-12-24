import type { Forecast, Market, PriceQuestion, PriceResult } from "../api/types";
import { showDay } from "../lib/dates";
import { chanceText, percent, perShare, trimmed } from "../lib/decimal";
import { count } from "../lib/words";
import cream from "../reports/Outcome.module.css";
import { CALL } from "../reports/words";
import { levelOf } from "../run/question";
import css from "./PriceOutcome.module.css";
import { counted, deed, gapText, wasSplit } from "./words";

interface Props {
  question: PriceQuestion;
  result: PriceResult;
  /** What counts of ours, if anything. Unknown as long as the runs are not there. */
  forecast: Forecast | null | "unknown";
  market: Market | null;
}

/** What really happened, and how close the forecast came to it. */
export function PriceOutcome({ question, result, forecast, market }: Props) {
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
        {forecast !== "unknown" && <Close forecast={forecast} market={market} />}
      </div>
    </section>
  );
}

/** Our chance on a line from no to yes, Polymarket's below it, and the end that came true. */
function Close({ forecast, market }: { forecast: Forecast | null; market: Market | null }) {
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
  const theirs = market?.status === "saved" && market.price != null ? market.price : null;
  const away = (chance: string) => count(answer ? 100 - percent(chance) : percent(chance), "point");
  return (
    <div>
      <h2>
        {answer ? "The answer was yes" : "The answer was no"}, we said {chanceText(forecast.median)}
      </h2>
      <div className={css.line} aria-hidden="true">
        <Mark name="We" chance={forecast.median} look={css.ours} />
        {theirs && <Mark name="Polymarket" chance={theirs} look={css.theirs} />}
        <span className={`${css.end ?? ""} ${answer ? "" : (css.true ?? "")}`}>No, 0%</span>
        <span className={`${css.end ?? ""} ${css.yes ?? ""} ${answer ? (css.true ?? "") : ""}`}>
          Yes, 100%
        </span>
      </div>
      <p className={cream.text}>
        {call && <strong>{CALL[call]} </strong>}
        We were {away(forecast.median)} away from what happened
        {theirs && `, Polymarket ${away(theirs)}`}. One question proves little, so the{" "}
        <a className={css.lab} href="/lab?question=closes_above">Lab</a> adds them up.
      </p>
    </div>
  );
}

function Mark({ name, chance, look }: { name: string; chance: string; look: string | undefined }) {
  const at = percent(chance);
  return (
    <span className={look} style={{ left: `${at}%` }}>
      {/* It leans to the middle, so that it does not stick out at the ends. */}
      <span style={{ transform: `translateX(-${at}%)` }}>
        {name} {at}%
      </span>
    </span>
  );
}
