import { expect, it } from "vitest";
import { paceKeeper } from "./pace";

const watch = (times: number[]) => {
  const pace = paceKeeper();
  return times.map((time) => pace(time)).filter((answer) => answer === "too slow").length;
};

it("notices a device on which the scene crawls", () => {
  expect(watch(Array.from({ length: 24 }, () => 0.1))).toBe(2);
});

it("forgives a long frame, and 30 frames a second on a phone", () => {
  const phone = Array.from({ length: 90 }, () => 1 / 30);
  expect(watch(phone)).toBe(0);
  expect(watch([0.9, 0.3, ...phone])).toBe(0);
});
