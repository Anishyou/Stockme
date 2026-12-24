import { expect, it } from "vitest";
import { paceKeeper } from "./pace";

const watch = (times: number[], follows = true) => {
  const pace = paceKeeper();
  return times.map((time) => pace(time, follows)).filter((answer) => answer !== "fine");
};
const crawl = Array.from({ length: 12 }, () => 0.1);
const phone = Array.from({ length: 90 }, () => 1 / 30);

it("asks for a coarser picture first, and gives up only if that does not help", () => {
  expect(watch(crawl)).toEqual(["coarser"]);
  expect(watch([...crawl, ...crawl])).toEqual(["coarser", "too slow"]);
  expect(watch([...crawl, ...phone, ...crawl])).toEqual(["coarser", "coarser"]);
});

it("forgives a long frame, and 30 frames a second on a phone", () => {
  expect(watch(phone)).toEqual([]);
  expect(watch([0.9, 0.3, ...phone])).toEqual([]);
});

it("does not take a rest between two pictures for a slow device", () => {
  // Somebody moves the mouse slowly over the finished scene, which draws only then.
  expect(watch(Array.from({ length: 60 }, () => 0.15), false)).toEqual([]);
});
