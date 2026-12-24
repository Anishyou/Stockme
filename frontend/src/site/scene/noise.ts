import { scatter } from "../../lib/scatter";

/** Texels along one side of the block, and how often its coarsest pattern fits into it */
export const SIDE = 48;
const CELLS = 4;

/**
 * A block of smooth noise that repeats without a seam. The mockup worked the noise out for
 * every point of the picture. Looking it up here instead takes a small part of the time.
 */
export function noiseBlock(): Uint8Array<ArrayBuffer> {
  const sum = new Float32Array(SIDE ** 3);
  for (const [cells, weight, seed] of [
    [CELLS, 0.55, 1],
    [CELLS * 2, 0.29, 2],
    [CELLS * 4, 0.16, 3],
  ] as const) {
    const corners = Float32Array.from({ length: cells ** 3 }, (_, i) => scatter(i + seed * 5003));
    const corner = (x: number, y: number, z: number) =>
      corners[(x % cells) + cells * ((y % cells) + cells * (z % cells))] ?? 0;
    // For each texel along a side: the corner before it, and the smooth share of the next one
    const steps = Array.from({ length: SIDE }, (_, i) => {
      const at = (i / SIDE) * cells;
      const part = at - Math.floor(at);
      return { from: Math.floor(at), share: part * part * (3 - 2 * part) };
    });
    let i = 0;
    for (const z of steps)
      for (const y of steps)
        for (const x of steps) {
          const line = (dy: number, dz: number) => {
            const a = corner(x.from, y.from + dy, z.from + dz);
            return a + (corner(x.from + 1, y.from + dy, z.from + dz) - a) * x.share;
          };
          const near = line(0, 0) + (line(1, 0) - line(0, 0)) * y.share;
          const far = line(0, 1) + (line(1, 1) - line(0, 1)) * y.share;
          sum[i] = (sum[i] ?? 0) + weight * (near + (far - near) * z.share);
          i += 1;
        }
  }
  return Uint8Array.from(sum, (value) => Math.round(value * 255));
}
