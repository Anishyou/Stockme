export interface Bar {
  /** Percent of the width of the lane */
  left: number;
  width: number;
  /** A value below zero grows to the left */
  below: boolean;
}

/** Bars that share one zero, so that a loss points the other way. Only for drawing. */
export function barsOf(values: number[]): Bar[] {
  const low = Math.min(0, ...values);
  const span = Math.max(0, ...values) - low;
  if (span === 0) return values.map(() => ({ left: 0, width: 0, below: false }));
  const place = (value: number) => ((value - low) / span) * 100;
  return values.map((value) => ({
    left: place(Math.min(0, value)),
    width: (Math.abs(value) / span) * 100,
    below: value < 0,
  }));
}
