/** The blue panel in pixels, and what of it the words leave free */
export interface Room {
  width: number;
  height: number;
  /** From the edge of the panel to the words */
  rim: number;
  /** Where the words end: downwards and to the right */
  below: number;
  beside: number;
  /** Where the bar at the foot begins */
  bar: number;
}

export interface Spot {
  x: number;
  y: number;
}

/** Where everything in the picture stands */
export interface View {
  width: number;
  height: number;
  narrow: boolean;
  /** Nothing is drawn above this line where the words stand. */
  below: number;
  beside: number;
  /** The furthest of the lines */
  horizon: number;
  /** Where the share's own line is at home */
  low: number;
  /** Where it ends today. The answers begin here. */
  tip: Spot;
  /** The scale from a sure miss to a sure beat. A picture without a question has none. */
  scale: { x: number; top: number; bottom: number } | null;
}

/** The room for the card with the answer, to the right of the scale */
export const CARD = 218;
export const NARROW = 900;

export function viewFor({ width, height, rim, below, beside, bar }: Room, asks = true): View {
  const narrow = width < NARROW;
  const horizon = narrow ? below + 96 : Math.min(below + 46, bar - 150);
  const low = mixDown(horizon, bar, narrow ? 0.62 : 0.6);
  const shared = { width, height, narrow, below, beside, horizon, low };
  if (!asks) return { ...shared, tip: { x: width + 40, y: low }, scale: null };
  const scale = narrow
    ? { x: Math.round(width * 0.8), top: below + 56, bottom: bar - 52 }
    : { x: width - rim - CARD, top: Math.max(84, height * 0.15), bottom: bar - 64 };
  const x = narrow ? width * 0.36 : Math.min(Math.max(width * 0.59, beside + 60), scale.x - 170);
  return { ...shared, scale, tip: { x, y: (scale.top + scale.bottom) / 2 } };
}

const mixDown = (top: number, bottom: number, share: number) => top + (bottom - top) * share;

/** The height at which a chance from 0 to 100 stands on the scale */
export function heightOf({ scale, tip }: View, chance: number): number {
  return scale ? scale.bottom + (scale.top - scale.bottom) * (chance / 100) : tip.y;
}
