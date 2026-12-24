import { expect, it } from "vitest";
import { isUnfinished, looksLikeThousands, readNumber } from "./typedNumber";

const EPS = { whole: 10, places: 4 };

it.each([
  ["1.45", "1.45"],
  ["1,45", "1.45"],
  [" 1,45 ", "1.45"],
  ["-0,20", "-0.20"],
  ["−1.5", "-1.5"],
  ["+3.25", "3.25"],
  [",5", "0.5"],
  ["2.", "2"],
  ["007.5", "7.5"],
  ["1234", "1234"],
  ["-0", "0"],
  // Never one thousand and more
  ["1.234", "1.234"],
  ["1,234", "1.234"],
])("reads %s as %s", (typed, value) => {
  expect(readNumber(typed, EPS)).toEqual({ value });
});

it.each([
  ["1.234,50", /thousands/],
  ["1,234.50", /thousands/],
  ["1.234.567", /thousands/],
  ["1 234", /thousands/],
  ["1'234", /thousands/],
  ["€1.45", /only the number/],
  ["1.45%", /only the number/],
  ["1e5", /only the number/],
  ["NaN", /only the number/],
  ["-", /only the number/],
  ["1.23456", /At most 4 digits after/],
  ["12345678901", /At most 10 digits before/],
])("refuses %s instead of guessing", (typed, words) => {
  expect(readNumber(typed, EPS)).toEqual({ problem: expect.stringMatching(words) as string });
});

it("knows an empty field from a zero", () => {
  expect(readNumber("  ", EPS)).toBeNull();
  expect(readNumber("0", EPS)).toEqual({ value: "0" });
});

it("notices what could have been meant as thousands", () => {
  expect(["1.234", "1,234", "-12.345"].map(looksLikeThousands)).toEqual([true, true, true]);
  expect(["1.23", "0.234", "1.2345", "1234"].map(looksLikeThousands)).toEqual(Array(4).fill(false));
});

it("does not complain while somebody is still typing", () => {
  expect(["", "-", "1.", "12"].map(isUnfinished)).toEqual(Array(4).fill(true));
  expect(["1.5x", "1.2.3"].map(isUnfinished)).toEqual([false, false]);
});
