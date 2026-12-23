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
