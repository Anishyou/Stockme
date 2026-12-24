/** Between 0 and 1. Looks random, but is the same every time. */
export function scatter(seed: number): number {
  const x = Math.sin(seed * 127.1) * 43758.5453;
  return x - Math.floor(x);
}
