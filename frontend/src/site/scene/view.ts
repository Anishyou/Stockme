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
  bar: number;
  /** From the edge of the panel to its words */
  rim: number;
  /** No line of the distance reaches higher than this. */
  distance: number;
  /** Where the share's own line is at home */
  low: number;
  /** Where it ends today. The answers begin here. */
  tip: Spot;
  /** The scale from "surely not" to "surely up". A picture without a question has none. */
  scale: { x: number; top: number; bottom: number } | null;
}

/** The room for the arguments and the answer, to the right of the scale */
const CARDS = 256;
export const NARROW = 900;

export function viewFor({ width, height, rim, below, beside, bar }: Room, asks = true): View {
  const narrow = width < NARROW;
  const shared = { width, height, narrow, below, beside, bar, rim };
  if (!asks) {
    const distance = below + (narrow ? 60 : 16);
    const low = distance + (height - distance) * 0.6;
    return { ...shared, distance, low, tip: { x: width + 40, y: low }, scale: null };
  }
  // The distance stays low, so that the scale stands on plain blue.
  const distance = Math.max(height * (narrow ? 0.75 : 0.65), below + 14);
  const low = narrow ? bar - 38 : distance + (bar - distance) * 0.5;
  const top = narrow ? below + 44 : Math.max(82, height * 0.13);
  const bottom = Math.min(bar - (narrow ? 32 : 42), (distance - top / 4) / 0.75);
  const x = narrow ? Math.round(width * 0.81) : width - rim - Math.min(CARDS, width * 0.225);
  return {
    ...shared,
    distance,
    low,
    scale: { x, top, bottom },
    tip: {
      x: narrow ? width * 0.4 : Math.min(Math.max(width * 0.57, beside + 100), x - 160),
      y: (top + bottom) / 2,
    },
  };
}

/** The height at which a chance from 0 to 100 stands on the scale */
export function heightOf({ scale, tip }: View, chance: number): number {
  return scale ? scale.bottom + (scale.top - scale.bottom) * (chance / 100) : tip.y;
}
