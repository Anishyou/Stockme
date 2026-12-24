import { expect, it } from "vitest";
import { judgeAt, median, runAt, seat, timing } from "./lock";

const ANSWERS = [70, 58, 72, 64, 69];

it("locks the middle answer, whatever the order", () => {
  expect(median(ANSWERS)).toBe(69);
  expect(median([80, 39, 81, 41])).toBe(61);
  expect(median([40])).toBe(40);
});

it("lets the outer answers drop out in pairs, the furthest first", () => {
  const time = timing(ANSWERS.length);
  const out = (s: number) =>
    seat(ANSWERS).flatMap((judge, i) => (judgeAt(s, i, judge, time).out > 0.99 ? judge.answer : []));
  expect(out(time.cuts)).toEqual([]);
  expect(out(time.cuts + 0.21)).toEqual([58, 72]);
  expect(out(time.cuts + time.each + 0.21)).toEqual([70, 58, 72, 64]);
  expect(out(time.done)).toEqual([70, 58, 72, 64]);
});

it.each([1, 2, 5, 6, 25])("has all of %i judges on the scale before the first drops out", (n) => {
  const answers = Array.from({ length: n }, (_, i) => i * 4);
  const time = timing(n);
  seat(answers).forEach((judge, i) => {
    expect(judgeAt(time.cuts, i, judge, time)).toEqual({ given: 1, out: 0 });
  });
  expect(time.done).toBeLessThan(5);
});

it("runs on to the middle answer only after the others are out, and then stops", () => {
  const time = timing(5);
  expect(runAt(-1, time)).toBe(0);
  expect(runAt(time.snap, time)).toBe(0);
  expect(time.snap).toBeGreaterThan(time.cuts + time.each);
  expect(runAt(time.done, time)).toBe(1);
});
