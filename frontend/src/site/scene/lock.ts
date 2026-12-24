/**
 * The lock in seconds after the press: the judges give their answers one by one, the outer ones
 * drop out in pairs, and the line runs on to the middle one, where it stays.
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

const FIRST_ANSWER = 0.35;
const ANSWERING = 0.75;
const DROP = 0.2;
const RUN = 0.6;

export function timing(judges: number): Timing {
  const pairs = Math.max(1, Math.floor((judges - 1) / 2));
  const step = Math.min(0.11, 0.9 / Math.max(1, judges));
  const each = Math.min(0.34, 0.9 / pairs);
  const cuts = FIRST_ANSWER + ANSWERING + step * judges + 0.6;
  const snap = cuts + each * pairs + 0.25;
  return { step, cuts, each, snap, done: snap + RUN };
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

/** How far one judge has come to its answer, and how far it has dropped out again */
export function judgeAt(s: number, judge: number, { depth, middle }: Seat, time: Timing) {
  if (s < 0) return { given: 0, out: 0 };
  return {
    given: easeBoth((s - FIRST_ANSWER - time.step * judge) / ANSWERING),
    out: middle ? 0 : easeOut((s - time.cuts - time.each * depth) / DROP),
  };
}

/** How far the line of the share has run on to the locked answer */
export const runAt = (s: number, { snap }: Timing) => easeOut((s - snap) / RUN);
