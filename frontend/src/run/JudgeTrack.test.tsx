import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { layOut } from "./judgeLayout";
import { JudgeTrack } from "./JudgeTrack";
import { FINISHED, type Reveal } from "./useReveal";

/** What the lock scene shows at one moment */
function show(answers: number[], median: number, reveal: Reveal) {
  const { container } = render(
    <JudgeTrack
      layout={layOut(answers, 900)}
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
  const winners = show([39, 41, 80, 81], 61, MEETING).filter((dot) => dot.winner);
  expect(winners.map((dot) => dot.text)).toEqual(["61", "61"]);
  expect(winners[0]?.at).toContain("translate(61%");
  expect(winners[1]?.at).toBe(winners[0]?.at);
});

it("leaves an empty ring where the middle answer stood", () => {
  const before = show([58, 72, 69], 69, { ...MEETING, met: false })[2];
  const rings = show([58, 72, 69], 69, FINISHED).slice(3);
  expect(rings).toEqual([{ text: "", at: before?.at, winner: false }]);
});

it("keeps the answers of both middle judges if neither of them is the median", () => {
  const rings = show([39, 81], 61, FINISHED).slice(2);
  expect(rings.map((ring) => ring.text)).toEqual(["39", "81"]);
});

it("does not tell a screen reader the answers before the scene is over", () => {
  show([58, 72, 69], 69, MEETING);
  const early = screen.getByRole("img").getAttribute("aria-label");
  expect(early).toBe("3 of 3 judges have answered. The answers stay hidden until the lock.");
  show([58, 72, 69], 69, FINISHED);
  expect(screen.getByRole("img", { name: "Judges range from 58 to 72 percent" })).toBeVisible();
});
