import { expect, it } from "vitest";
import { spread } from "./spread";

/** Dots of 40 pixels, so their numbers are free from 32 pixels on */
const dots = (...at: [x: number, y: number][]) => at.map(([x, y]) => ({ x, y, size: 40 }));
const after = (all: ReturnType<typeof dots>, width = 300) => {
  const aside = spread(all, width);
  return all.map((dot, i) => dot.x + (aside[i] ?? 0));
};
const gaps = (all: number[]) => all.slice(1).map((x, i) => x - (all[i] ?? 0));

it("leaves dots where they are if all can be read", () => {
  expect(spread(dots([20, 60], [60, 60], [62, 100]), 300)).toEqual([0, 0, 0]);
});

it("makes room for the numbers of three dots at nearly the same place", () => {
  const places = after(dots([58, 150], [61, 150], [66, 150]));
  expect(Math.min(...gaps(places))).toBeGreaterThanOrEqual(31);
  // Nobody goes further than needed, so the middle one hardly moves.
  expect(Math.abs((places[1] ?? 0) - 61)).toBeLessThan(5);
});

it("pushes on the next one if there is no room before it", () => {
  const places = after(dots([58, 150], [61, 150], [95, 150]));
  expect(Math.min(...gaps(places))).toBeGreaterThanOrEqual(31);
});

it("never leaves the chart", () => {
  const places = after(dots([0, 0], [2, 0], [5, 0], [299, 0], [300, 0]));
  expect(Math.min(...gaps(places))).toBeGreaterThanOrEqual(31);
  expect(places[0]).toBeGreaterThanOrEqual(0);
  expect(places.at(-1)).toBeLessThanOrEqual(300);
});
