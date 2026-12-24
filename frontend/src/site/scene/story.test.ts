import { expect, it } from "vitest";
import { timing } from "./lock";
import { finished, Story } from "./story";

const ANSWERS = [70, 58, 72, 64, 69];

function run(story: Story, seconds: number) {
  for (let i = 0; i < seconds * 50; i++) story.advance(0.02);
}

it("locks after the press and not before", () => {
  const story = new Story(ANSWERS);
  run(story, 9);
  expect(story.locked).toBe(false);
  story.lock();
  run(story, timing(5).done - 0.1);
  expect(story.locked).toBe(false);
  run(story, 0.2);
  expect(story.locked).toBe(true);
});

it("stops the price once the answer is locked, while the distance moves on", () => {
  const story = finished(ANSWERS);
  const { trade, drift } = story;
  run(story, 2);
  expect(story.trade).toBe(trade);
  expect(story.drift).toBeGreaterThan(drift + 1.9);
});

it("keeps the last picture for a moment when the next question comes", () => {
  const story = finished(ANSWERS);
  story.reopen([36, 27, 42]);
  expect(story.before?.answers).toEqual(ANSWERS);
  expect(story.rest).toBe(1);
  expect(story.locked).toBe(false);
  run(story, 1);
  expect(story.rest).toBe(0);
});

it("asks for every picture only while something happens", () => {
  const story = new Story(ANSWERS);
  expect(story.busy).toBe(false);
  story.lock();
  expect(story.busy).toBe(true);
  run(story, 6);
  expect(story.busy).toBe(false);
  story.reopen(ANSWERS);
  expect(story.busy).toBe(true);
  run(story, 1);
  story.join([...ANSWERS, 60]);
  expect(story.busy).toBe(true);
});

it("does not start the lock again when it is pressed twice", () => {
  const story = new Story(ANSWERS);
  story.lock();
  run(story, 1);
  const { since } = story;
  story.lock();
  expect(story.since).toBe(since);
});
