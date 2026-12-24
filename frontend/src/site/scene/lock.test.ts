import { expect, it } from "vitest";
import { judgeAt, median, progressAt, seat, timing } from "./lock";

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
    expect(judgeAt(time.cuts, i, judge, time)).toEqual({ flight: 1, out: 0 });
  });
  expect(time.done).toBeLessThan(5);
});

it("closes the shell only after the answer is fixed, and then stops", () => {
  const time = timing(5);
  expect(progressAt(-1, time)).toEqual({ heat: 0, snap: 0, shell: 0 });
  expect(progressAt(time.snap, time)).toEqual({ heat: 1, snap: 0, shell: 0 });
  expect(progressAt(time.done, time)).toEqual({ heat: 0, snap: 1, shell: 1 });
});
