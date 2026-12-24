/** A dot of a chart, in pixels */
interface Dot {
  x: number;
  y: number;
  size: number;
}

/** So close may two dots be, as a share of what it takes to not touch. The numbers stay free. */
const CLOSEST = 0.8;
const ROUNDS = 200;

/**
 * How far each dot has to step to the side so that all their numbers can be read. The height
 * stays, since it is what the chart is about. All dots stay between 0 and the width.
 */
export function spread(dots: Dot[], width: number): number[] {
  const at = dots.map((dot) => dot.x);
  const near = dots.flatMap((left, i) =>
    dots.slice(i + 1).map((right, k) => {
      const reach = (CLOSEST * (left.size + right.size)) / 2;
      const height = Math.abs(left.y - right.y);
      // How far apart they have to stand side by side
      return { i, j: i + 1 + k, needed: Math.sqrt(Math.max(0, reach ** 2 - height ** 2)) };
    }),
  );
  const pairs = near.filter(({ needed }) => needed > 0);
  // To make room for one can push it into the next, so this goes round until all have theirs.
  for (let round = 0; round < ROUNDS; round++) {
    for (const { i, j, needed } of pairs) {
      const [left = 0, right = 0] = [at[i], at[j]];
      const missing = needed - (right - left);
      if (missing <= 0) continue;
      at[i] = Math.max(0, left - missing / 2);
      at[j] = Math.min(width, right + missing / 2);
    }
  }
  return dots.map((dot, i) => Math.round((at[i] ?? dot.x) - dot.x));
}
