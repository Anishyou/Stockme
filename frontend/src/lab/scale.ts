import type { Interval } from "../api/types";

/** A difference between two errors, and how far it could be off. Only for drawing. */
export interface Difference {
  mean: number;
  interval: Interval | null;
}

/** Small differences stay small on the smallest scale. */
const LIMITS = [0.05, 0.1, 0.2, 0.3, 0.5, 1];
/** One range of a version with hardly any data must not squeeze all others into a dot. */
const WIDEST = 0.3;

/**
 * How far a scale reaches to both sides of zero, as a round number. All means fit in. A
 * range that is wider than the scale is drawn up to its end, with an arrow.
 */
export function limitFor(differences: Difference[]): number {
  const mean = Math.max(0, ...differences.map((d) => Math.abs(d.mean)));
  const ends = differences.flatMap(({ interval }) =>
    interval ? [Math.abs(interval.low), Math.abs(interval.high)] : [],
  );
  const wanted = Math.max(mean * 1.1, Math.min(WIDEST, Math.max(0, ...ends)));
  return LIMITS.find((limit) => limit >= wanted) ?? 1;
}

/** Where a value stands between the two ends of the scale, in percent of its width. */
export const place = (value: number, limit: number) =>
  Math.min(100, Math.max(0, ((value + limit) / (2 * limit)) * 100));
