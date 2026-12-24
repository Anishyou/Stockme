/**
 * The lock scene in seconds after the press on "lock", as in the mockup: the judges fly to the
 * scale one by one, the outer answers drop out in pairs, the middle one is locked, and
 * everything stops.
 */
export interface Timing {
  /** From one judge's start to the next one's */
  step: number;
  /** The first pair drops out */
  cuts: number;
  /** From one pair to the next */
  each: number;
  /** The middle answer is fixed */
  snap: number;
  done: number;
}

export const FIRST_FLIGHT = 0.35;
const FLIGHT = 0.75;
const DROP = 0.2;

export function timing(judges: number): Timing {
  const pairs = Math.max(1, Math.floor((judges - 1) / 2));
  const step = Math.min(0.11, 0.9 / judges);
  const each = Math.min(0.24, 0.9 / pairs);
  const cuts = FIRST_FLIGHT + FLIGHT + step * judges + 0.35;
  const snap = cuts + each * pairs + 0.25;
  return { step, cuts, each, snap, done: snap + 0.95 };
}

/** One judge's answer among all of them */
export interface Seat {
  answer: number;
  /** Place from the lowest answer to the highest */
  rank: number;
  /** Pairs that drop out before this one */
  depth: number;
  middle: boolean;
}

export function seat(answers: number[]): Seat[] {
  const order = answers.map((answer, i) => ({ answer, i })).sort((a, b) => a.answer - b.answer);
  const rank = new Map(order.map(({ i }, place) => [i, place]));
  const pairs = Math.floor((answers.length - 1) / 2);
  return answers.map((answer, i) => {
    const place = rank.get(i) ?? 0;
    const depth = Math.min(place, answers.length - 1 - place);
    return { answer, rank: place, depth, middle: depth >= pairs };
  });
}

export function median(answers: number[]): number {
  const middle = seat(answers).filter((judge) => judge.middle);
  return Math.round(middle.reduce((sum, judge) => sum + judge.answer, 0) / middle.length);
}

export const clamp = (x: number) => Math.max(0, Math.min(1, x));
export const mix = (from: number, to: number, share: number) => from + (to - from) * share;
export const easeOut = (x: number) => 1 - (1 - clamp(x)) ** 3;
export const easeBoth = (x: number) => {
  const t = clamp(x);
  return t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2;
};

/** How far the whole scene has got at one moment. Every value runs from 0 to 1. */
export interface Progress {
  /** The argument boils up while the judges answer. */
  heat: number;
  /** The border between the two sides moves to the middle answer. */
  snap: number;
  /** The shell closes over the ball. */
  shell: number;
}

export function progressAt(s: number, { snap }: Timing): Progress {
  if (s < 0) return { heat: 0, snap: 0, shell: 0 };
  return {
    heat: clamp(s / 0.3) * (1 - clamp((s - snap) / 0.1)),
    snap: clamp((s - snap) / 0.12),
    shell: easeBoth((s - snap - 0.14) / 0.7),
  };
}

/** How far one judge has flown to the scale, and how far it has dropped out again */
export function judgeAt(s: number, judge: number, { depth, middle }: Seat, time: Timing) {
  if (s < 0) return { flight: 0, out: 0 };
  return {
    flight: easeBoth((s - FIRST_FLIGHT - time.step * judge) / FLIGHT),
    out: middle ? 0 : easeOut((s - time.cuts - time.each * depth) / DROP),
  };
}
