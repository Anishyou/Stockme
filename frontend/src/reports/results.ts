import type { EarningsEvent, EpsBasis, Forecast, Question, Result } from "../api/types";

/** The newest one counts. The others are its history. */
export const newest = (results: Result[], question: Question): Result | null =>
  results
    .filter((result) => result.question === question)
    .reduce<Result | null>((last, next) => (last && last.number > next.number ? last : next), null);

/**
 * The estimate that a reported figure is drawn beside: the one in the forecast, or without a
 * forecast the event's own. Null if the figure is on another basis or in another currency.
 * Whether a forecast was right is not decided here. The API says that.
 */
export function estimateFor(
  event: EarningsEvent,
  forecast: Forecast | null,
  result: Result,
): string | null {
  const on = (basis: EpsBasis | null, currency: string) =>
    basis === result.eps_basis && currency === result.currency;
  if (forecast) return on(forecast.eps_basis, forecast.currency) ? forecast.eps_estimate : null;
  return on(event.eps_basis, event.currency) ? result.event_eps_estimate : null;
}
