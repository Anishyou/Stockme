import type { EarningsEvent, EpsBasis, ReportChange } from "../api/types";
import { minus } from "../lib/decimal";

/** What the form says now. `reportAt` is null if nobody touched the time. */
export interface Entered {
  reportAt: Date | null;
  estimate: string | null;
  basis: EpsBasis;
  currency: string;
}

const sameNumber = (a: string | null, b: string | null) =>
  a === null || b === null ? a === b : !/[1-9]/.test(minus(a, b) ?? "1");

export const newMeasure = (event: EarningsEvent, entered: Pick<Entered, "basis" | "currency">) =>
  entered.basis !== event.eps_basis || entered.currency !== event.currency;

/**
 * Only what is different. A field that is sent counts as set by the owner from then on, and
 * no source changes it any more.
 *
 * An estimate from a source goes away together with the basis it was on. If it holds for the
 * new one as well, it has to be sent again, although it is the same.
 */
export function changesTo(
  event: EarningsEvent,
  entered: Entered,
  keepsEstimate: boolean,
): ReportChange {
  const change: ReportChange = {};
  const { reportAt, estimate, basis, currency } = entered;
  if (reportAt && reportAt.getTime() !== new Date(event.report_at).getTime()) {
    change.report_at = reportAt.toISOString();
  }
  const measured = newMeasure(event, entered);
  if (!sameNumber(estimate, event.eps_estimate) || (measured && keepsEstimate && estimate !== null)) {
    change.eps_estimate = estimate;
  }
  if (basis !== event.eps_basis) change.eps_basis = basis;
  if (currency !== event.currency) change.currency = currency;
  return change;
}
