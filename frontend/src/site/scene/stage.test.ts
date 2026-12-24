import { expect, it } from "vitest";
import { Stage, TEAM } from "./stage";

const ANSWERS = [70, 58, 72, 64, 69];

function run(stage: Stage, seconds: number) {
  for (let i = 0; i < seconds * 50; i++) stage.advance(0.02);
}

function lockedStage() {
  const stage = new Stage(ANSWERS);
  stage.lock();
  run(stage, 5);
  return stage;
}

it("stops for good once the answer is locked", () => {
  const stage = lockedStage();
  expect(stage.locked).toBe(true);
  expect(stage.moving).toBe(false);
  const { clock, agents } = stage;
  run(stage, 1);
  expect(stage.clock).toBe(clock);
  expect(stage.agents.map(({ x, y }) => [x, y])).toEqual(agents.map(({ x, y }) => [x, y]));
});

it("sets the seam at the height of the middle answer", () => {
  const stage = lockedStage();
  expect(stage.answer).toBe(69);
  expect(stage.level).toBeCloseTo(0.38);
});

it("moves again for the pointer and for late news, and the answer stays", () => {
  const stage = lockedStage();
  stage.pointer.x = 0.4;
  expect(stage.moving).toBe(true);
  run(stage, 3);
  expect(stage.moving).toBe(false);
  stage.throwNews();
  expect(stage.moving).toBe(true);
  run(stage, 2);
  expect(stage.moving).toBe(false);
  expect(stage.answer).toBe(69);
});

it("keeps the locked answer on the ball until it is glass again", () => {
  const stage = lockedStage();
  stage.setAnswers([36, 27, 42, 31, 34]);
  stage.reopen();
  run(stage, 0.4);
  expect(stage.answer).toBe(69);
  run(stage, 0.6);
  expect(stage.answer).toBe(34);
  expect(stage.progress).toEqual({ heat: 0, snap: 0, shell: 0 });
});

it("lets a judge who joins fly in from the side", () => {
  const stage = new Stage(ANSWERS);
  stage.setAnswers([...ANSWERS, 61]);
  stage.advance(0);
  const joined = () => stage.agents[TEAM.length + ANSWERS.length];
  const { width, x, ball } = stage.frame;
  expect(joined()?.x).toBeGreaterThan((width - x) / ball);
  run(stage, 1.5);
  expect(Math.abs(joined()?.x ?? 99)).toBeLessThan(2.6);
});

it("sends no claims once it is locked", () => {
  const stage = new Stage(ANSWERS);
  expect(stage.shards(stage.paths()).some(({ alpha }) => alpha > 0.5)).toBe(true);
  const locked = lockedStage();
  expect(locked.shards(locked.paths()).every(({ alpha }) => alpha === 0)).toBe(true);
});
