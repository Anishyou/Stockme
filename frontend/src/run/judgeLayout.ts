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
  /** This one answer is the median. */
  counts: boolean;
}

export interface Layout {
  size: number;
  height: number;
  /** Pairs of outer answers that drop out */
  pairs: number;
  dots: Dot[];
  waiting: { left: number; up: number }[];
  /** With an even number of judges, the two answers that the median lies between. */
  between: [number, number] | null;
}

const TALLEST = 200;
/** The answer that counts is always this big, so that its number fits. */
export const MARK = 36;

/** Big dots have room for their number, small ones do not. */
function dotSize(judges: number, width: number): number {
  if (judges <= 15 && judges * 38 <= width) return MARK;
  return judges * 16 <= width ? 14 : 8;
}

export const pairsOf = (judges: number) => Math.floor((judges - 1) / 2);

/**
 * The median stands on the line itself. The answers next to it stack upward where they are
 * closer together than one dot is wide. `settled` means that nobody waits any more.
 */
export function layOut(
  answers: (number | null)[],
  width: number,
  median: number | null = null,
  settled = false,
): Layout {
  const judges = answers.length;
  const size = dotSize(judges, width);
  const order = answers
    .map((answer, judge) => ({ answer: answer ?? 50, judge }))
    .sort((a, b) => a.answer - b.answer || a.judge - b.judge);
  const pairs = pairsOf(judges);
  const depthAt = (place: number) => Math.min(place, judges - 1 - place);

  const answered = answers.some((answer) => answer !== null);
  const middle = order.filter((_, place) => depthAt(place) >= pairs);
  const [low, high = low] = middle;
  const agree = low !== undefined && high?.answer === low.answer;
  const counting = answered && median !== null && agree ? low.judge : undefined;
  const between: Layout["between"] =
    answered && median !== null && low && high && !agree ? [low.answer, high.answer] : null;

  // From the median outward, so that nothing pushes it off the line.
  const centre = median ?? 50;
  const px = (from: number, to: number) => (Math.abs(to - from) / 100) * width;
  const underMark = median === null ? 0 : Math.ceil((MARK + 2) / (size + 3));
  const lanes = new Map<number, number>();
  const taken: { from: number; to: number }[] = [];
  const outward = [...order].sort(
    (a, b) => Math.abs(a.answer - centre) - Math.abs(b.answer - centre),
  );
  for (const { answer, judge } of outward) {
    if (judge === counting) {
      lanes.set(judge, 0);
      continue;
    }
    const nearMark = px(centre, answer) < (MARK + size) / 2 + 2;
    let lane = nearMark ? underMark : 0;
    for (; ; lane++) {
      const row = taken[lane];
      if (!row || px(answer <= centre ? row.from : row.to, answer) >= size + 2) break;
    }
    const row = taken[lane] ?? { from: answer, to: answer };
    taken[lane] = { from: Math.min(row.from, answer), to: Math.max(row.to, answer) };
    lanes.set(judge, lane);
  }
  const steps = answered ? Math.max(0, ...lanes.values()) : 0;
  // A crowd overlaps instead of growing without end.
  const step = Math.min(size + 3, steps > 0 ? TALLEST / steps : size + 3);
  const tallest = Math.max(size + steps * step, median === null ? 0 : MARK);
  const height = Math.round(26 + tallest + (settled ? 4 : size + 22));

  const rank = new Map(order.map(({ judge }, i) => [judge, i]));
  return {
    size,
    height,
    pairs,
    between,
    dots: answers.map((answer, judge) => {
      const depth = depthAt(rank.get(judge) ?? 0);
      return {
        answer,
        left: answer ?? 50,
        up: size / 2 + (lanes.get(judge) ?? 0) * step,
        depth,
        middle: depth >= pairs,
        counts: judge === counting,
      };
    }),
    waiting: answers.map((_, i) => ({
      left: ((i + 0.5) / judges) * 100,
      up: height - 26 - size / 2,
    })),
  };
}

/** Which answer became the forecast */
export function whatCounts(judges: number, halfway: boolean): string {
  if (judges === 1) return "A single answer";
  if (!halfway) {
    if (judges % 2 === 1) return "The middle answer counts";
    return judges === 2 ? "Both gave the same answer" : "Both middle answers are the same, and count";
  }
  return judges === 2
    ? "Halfway between the two answers counts"
    : "Halfway between the two middle answers counts";
}
