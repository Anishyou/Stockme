import { expect, it } from "vitest";
import { picture } from "./picture";
import { finished, Story } from "./story";
import { heightOf, viewFor, type Room } from "./view";

const ANSWERS = [77, 50, 86, 60, 69];
const DESK: Room = { width: 1412, height: 822, rim: 86, below: 480, beside: 655, bar: 730 };
const PHONE: Room = { width: 374, height: 900, rim: 12, below: 380, beside: 340, bar: 760 };

it.each([
  ["a wide window", DESK],
  ["a phone", PHONE],
])("keeps the words free on %s, at every moment", (_, room) => {
  const view = viewFor(room);
  const story = new Story(ANSWERS);
  for (let second = 0; second < 40; second++) {
    if (second === 20) story.lock();
    story.advance(1);
    const { ridges, lines, dots } = picture(story, view);
    const all = [...ridges, ...lines].flatMap(({ points }) => points);
    const over = [...all, ...dots].filter(({ x, y }) => x >= 0 && x < room.beside && y < room.below);
    expect(over).toEqual([]);
  }
});

it("ends the bright line at the middle answer", () => {
  const view = viewFor(DESK);
  const { lines } = picture(finished(ANSWERS), view);
  const ends = lines.filter(({ width, alpha }) => width > 4 && alpha === 1).map(({ points }) => points.at(-1));
  expect(ends).toContainEqual({ x: view.scale?.x, y: heightOf(view, 69) });
});

it("shows bull and bear while they argue, and not after the lock", () => {
  const view = viewFor(DESK);
  const tones = (story: Story) => new Set(picture(story, view).lines.map(({ tone }) => tone));
  expect(tones(new Story(ANSWERS))).toEqual(new Set(["white", "bull", "bear"]));
  expect(tones(finished(ANSWERS))).toEqual(new Set(["white"]));
});

it("writes numbers into the dots only where they do not cover each other", () => {
  const view = viewFor(PHONE);
  const texts = (answers: number[]) =>
    picture(new Story(answers), view).dots.flatMap(({ text }) => (text ? [text] : []));
  expect(texts(ANSWERS)).toEqual(["77", "50", "86", "60", "69"]);
  expect(texts([...ANSWERS, 40])).toEqual([]);
});

it("draws a price across the whole panel where no question is asked", () => {
  const view = viewFor(DESK, false);
  const { lines, dots } = picture(new Story([]), view);
  expect(dots).toEqual([]);
  const across = lines.at(-1)?.points.map(({ x }) => x) ?? [];
  expect(Math.min(...across)).toBeLessThan(0);
  expect(Math.max(...across)).toBeGreaterThan(DESK.width);
});
