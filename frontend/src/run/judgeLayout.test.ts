import { expect, it } from "vitest";
import { layOut } from "./judgeLayout";
import { FINISHED, scene } from "./useReveal";

it("keeps the middle answer and drops the others in pairs", () => {
  const { dots, pairs } = layOut([70, 58, 72, 64, 69], 800);
  expect(pairs).toBe(2);
  expect(dots.map((dot) => dot.depth)).toEqual([1, 0, 0, 1, 2]);
  expect(dots.filter((dot) => dot.middle).map((dot) => dot.answer)).toEqual([69]);
});

it("keeps two middle answers of an even panel", () => {
  const { dots } = layOut([10, 20, 30, 40], 800);
  expect(dots.filter((dot) => dot.middle).map((dot) => dot.answer)).toEqual([20, 30]);
});

it("stacks answers that are close together", () => {
  const { dots, height } = layOut([50, 50, 90], 800);
  expect(new Set(dots.map((dot) => dot.up)).size).toBe(2);
  expect(height).toBeGreaterThan(layOut([10, 50, 90], 800).height);
});

it("stays drawable with a crowd that agrees", () => {
  const { size, height } = layOut(Array<number>(500).fill(60), 280);
  expect(size).toBe(8);
  expect(height).toBeLessThan(300);
});

it("does not show in advance how close the answers will be", () => {
  expect(layOut([null, null, null], 800).height).toBe(layOut([null], 800).height);
});

it.each([1, 2, 5, 6, 100])("ends the lock scene of %i judges in order and in time", (judges) => {
  const steps = scene(judges);
  const moments = steps.map(([moment]) => moment);
  expect(moments).toEqual([...moments].sort((a, b) => a - b));
  expect(moments.at(-1)).toBeLessThan(6000);
  expect(steps.at(-1)?.[1]).toBe(FINISHED);
});

it("keeps the answer that counts on the line, however crowded it is there", () => {
  const { dots } = layOut([68, 69, 69, 70, 71], 280, 69, true);
  const counts = dots.filter((dot) => dot.counts);
  expect(counts).toHaveLength(1);
  expect(counts[0]).toMatchObject({ answer: 69, up: 18 });
  // Nobody else is so close that the two would cover each other.
  expect(dots.filter((dot) => !dot.counts).every((dot) => dot.up > 36)).toBe(true);
});

it("keeps no room for a waiting row once all have answered", () => {
  const answers = [29, 38, 41, 67, 80];
  const rows = (settled: boolean) => layOut(answers, 900, 41, settled).height;
  expect(rows(false) - rows(true)).toBeGreaterThanOrEqual(36);
});

it("says between which two answers the median of an even number lies", () => {
  expect(layOut([38, 41, 67, 80], 900, 54, true).between).toEqual([41, 67]);
  expect(layOut([38, 41, 41, 80], 900, 41, true).between).toBeNull();
  expect(layOut([38, 41, 80], 900, 41, true).between).toBeNull();
});
