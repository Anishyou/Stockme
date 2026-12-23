/** Where each judge's dot sits on the line from "sure miss" to "sure beat". */
export interface Dot {
  /** Its answer in percent, or null while there is none. */
  answer: number | null;
  /** Percent of the width of the track */
  left: number;
  /** Pixels above the line */
  up: number;
  /** Pairs that drop out before this one. The middle answers have the most. */
  depth: number;
  middle: boolean;
}

export interface Layout {
  size: number;
  height: number;
  /** Pairs of outer answers that drop out */
  pairs: number;
  dots: Dot[];
  waiting: { left: number; up: number }[];
}

const TALLEST = 200;

/** Big dots have room for their number, small ones do not. */
function dotSize(judges: number, width: number): number {
  if (judges <= 15 && judges * 38 <= width) return 36;
  return judges * 16 <= width ? 14 : 8;
}

export const pairsOf = (judges: number) => Math.floor((judges - 1) / 2);

export function layOut(answers: (number | null)[], width: number): Layout {
  const judges = answers.length;
  const size = dotSize(judges, width);
  const order = answers
    .map((answer, judge) => ({ answer: answer ?? 50, judge }))
    .sort((a, b) => a.answer - b.answer);

  // Dots stack upward when their answers are closer together than one dot is wide.
  const lanes = new Map<number, number>();
  const lastInLane: number[] = [];
  for (const { answer, judge } of order) {
    const free = lastInLane.findIndex(
      (last) => ((answer - last) / 100) * width >= size + 2,
    );
    const lane = free === -1 ? lastInLane.length : free;
    lastInLane[lane] = answer;
    lanes.set(judge, lane);
  }
  const answered = answers.some((answer) => answer !== null);
  const steps = answered ? lastInLane.length - 1 : 0;
  // A crowd overlaps instead of growing without end.
  const step = Math.min(size + 3, steps > 0 ? TALLEST / steps : size + 3);
  const height = Math.round(26 + size + steps * step + size + 22);

  const pairs = pairsOf(judges);
  const rank = new Map(order.map(({ judge }, i) => [judge, i]));
  return {
    size,
    height,
    pairs,
    dots: answers.map((answer, judge) => {
      const place = rank.get(judge) ?? 0;
      const depth = Math.min(place, judges - 1 - place);
      return {
        answer,
        left: answer ?? 50,
        up: size / 2 + (lanes.get(judge) ?? 0) * step,
        depth,
        middle: depth >= pairs,
      };
    }),
    waiting: answers.map((_, i) => ({
      left: ((i + 0.5) / judges) * 100,
      up: height - 26 - size / 2,
    })),
  };
}
