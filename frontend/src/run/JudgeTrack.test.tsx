import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { layOut } from "./judgeLayout";
import { JudgeTrack } from "./JudgeTrack";
import { FINISHED, type Reveal } from "./useReveal";

/** What the lock scene shows at one moment */
function show(answers: number[], median: number, reveal: Reveal) {
  const { container } = render(
    <JudgeTrack
      layout={layOut(answers, 900, median, true)}
      spoken={answers.map(() => true)}
      median={median}
      reveal={reveal}
      ends={["Sure miss", "Sure beat"]}
    />,
  );
  return [...container.querySelectorAll<HTMLElement>("[class*=place]")].map((dot) => ({
    text: dot.textContent,
    at: dot.style.transform,
    winner: dot.querySelector("[class*=winner]") !== null,
  }));
}
const MEETING: Reveal = { answered: Infinity, cut: Infinity, met: true, drop: false, done: false };

it("lets the two middle answers of an even number meet at the median", () => {
  // 39 and 41 are so close that 41 stands one row higher, at another height than 80.
  const dots = show([39, 41, 80, 81], 61, MEETING).filter((dot) => dot.at.startsWith("translate(61%"));
  expect(dots).toHaveLength(3);
  expect(new Set(dots.map((dot) => dot.at)).size).toBe(1);
  expect(dots.filter((dot) => dot.winner).map((dot) => dot.text)).toEqual(["61"]);
});

it("keeps the middle answer on the line, in cream and with its number", () => {
  const dots = show([58, 72, 69], 69, FINISHED);
  expect(dots.map((dot) => dot.text)).toEqual(["58", "72", "69"]);
  expect(dots.map((dot) => dot.winner)).toEqual([false, false, true]);
  expect(dots[2]?.at).toBe("translate(69%, -18px)");
});

it("puts the median of an even number between the two answers it lies between", () => {
  const dots = show([39, 81], 60, FINISHED);
  expect(dots.map((dot) => dot.text)).toEqual(["39", "81", "60"]);
  expect(dots.map((dot) => dot.winner)).toEqual([false, false, true]);
  expect(dots[0]?.at).toContain("translate(39%");
  expect(dots[2]?.at).toBe("translate(60%, -18px)");
  expect(screen.getByRole("img")).toHaveAccessibleName(
    "Judges range from 39 to 81 percent. Halfway between the two middle answers is 60 percent",
  );
});

it("does not tell a screen reader the answers before the scene is over", () => {
  show([58, 72, 69], 69, MEETING);
  const early = screen.getByRole("img").getAttribute("aria-label");
  expect(early).toBe("3 of 3 judges have answered. The answers stay hidden until the lock.");
  show([58, 72, 69], 69, FINISHED);
  expect(screen.getByRole("img", { name: "Judges range from 58 to 72 percent. The middle answer is 69 percent" })).toBeVisible();
});
