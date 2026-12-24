import type { Forecast as Locked, Result } from "../api/types";
import { chanceText } from "../lib/decimal";
import { callOf, chanceOf } from "../run/question";
import css from "./Forecast.module.css";
import { Scale } from "./Scale";
import { callText, deed } from "./words";

/** The locked answer, large. The number is only here once there is a lock. */
export function Answer({
  forecast,
  chanceOf,
}: {
  forecast: Locked;
  /** What the chance is about, right after it: "chance of a beat" */
  chanceOf: string;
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
    </div>
  );
}

/** The question about the index, smaller, with its own judges. */
export function SecondAnswer({
  company,
  forecast,
  index,
  result,
  who,
}: {
  company: string;
  forecast: Locked;
  index: string;
  result: Result | null;
  /** "We", or the name of another team */
  who: string;
}) {
  const chance = chanceText(forecast.median);
  const call = forecast.scoring?.call;
  return (
    <section aria-label="Second question" className={css.second}>
      <h2>Against the {index}</h2>
      <p>
        The second question: does the share beat the {index} in the first session?{" "}
        <strong>
          {result && call
            ? `${who} said ${chance}. It ${deed(result, null, index)}. ${callText(call, forecast.median)}`
            : `${chance} ${chanceOf("beats_index", index, null)}. ${callOf(company, forecast, index, null)}.`}
        </strong>
      </p>
      <Scale forecast={forecast} />
    </section>
  );
}
