import type { Forecast as Locked, Market, Result } from "../api/types";
import { chanceText } from "../lib/decimal";
import { MarketPrice } from "../run/MarketPrice";
import { callOf, chanceOf } from "../run/question";
import css from "./Forecast.module.css";
import { Scale } from "./Scale";
import { CALL, deed } from "./words";

/** The locked answer, large. The number is only here once there is a lock. */
export function Answer({
  forecast,
  chanceOf,
  market,
  gaveUp,
}: {
  forecast: Locked;
  /** What the chance is about, right after it: "chance of a beat" */
  chanceOf: string;
  market: Market | null;
  /** The market price did not come, and nobody asks for it any more */
  gaveUp: boolean;
}) {
  const chance = chanceText(forecast.median);
  // With decimals it would not fit into the sphere at its full size.
  const size = chance.length > 6 ? css.longer : chance.length > 4 ? css.long : undefined;
  return (
    <div className={css.answer}>
      <p className={css.sphere}>
        <strong className={size}>{chance}</strong>
        <span>{chanceOf}</span>
      </p>
      <Scale forecast={forecast} />
      {market && (
        <div className={css.market}>
          <MarketPrice market={market} gaveUp={gaveUp} />
        </div>
      )}
    </div>
  );
}

/** The question about the index, smaller, with its own judges. */
export function SecondAnswer({
  company,
  forecast,
  index,
  result,
}: {
  company: string;
  forecast: Locked;
  index: string;
  result: Result | null;
}) {
  const chance = chanceText(forecast.median);
  const call = forecast.scoring?.call;
  return (
    <section aria-label="Second question" className={css.second}>
      <p>
        Second question: will the stock beat the {index} in the first session?{" "}
        <strong>
          {result && call
            ? `We said ${chance}. It ${deed(result, null, index)}. ${CALL[call]}`
            : `${chance} ${chanceOf("beats_index", index, null)}. ${callOf(company, forecast, index, null)}.`}
        </strong>
      </p>
      <Scale forecast={forecast} />
    </section>
  );
}
