import { expect, it } from "vitest";
import { limitFor, place } from "./scale";

const difference = (mean: number, reach: number | null) => ({
  mean,
  interval: reach === null ? null : { low: mean - reach, high: mean + reach },
});

it("takes the first round number that all ranges fit in", () => {
  expect(limitFor([difference(-0.024, 0.03), difference(0.01, 0.06)])).toBe(0.1);
  expect(limitFor([])).toBe(0.05);
});

it("keeps a tiny difference small", () => {
  expect(limitFor([difference(0.001, null)])).toBe(0.05);
});

it("does not let one huge range squeeze the others, but shows every mean", () => {
  expect(limitFor([difference(0, 0.9), difference(0.01, 0.02)])).toBe(0.3);
  expect(limitFor([difference(-0.4, 0.5)])).toBe(0.5);
});

it("places values between both ends", () => {
  expect(place(0, 0.1)).toBe(50);
  expect(place(-0.05, 0.1)).toBe(25);
  expect(place(0.7, 0.1)).toBe(100);
});
