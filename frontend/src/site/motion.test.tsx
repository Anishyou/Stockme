import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { preferReducedMotion } from "../test/setup";
import { MotionSwitch, PauseButton, useBeats } from "./motion";

function Loop() {
  const [ref, beat] = useBeats(100, 7);
  return <p ref={ref}>Beat {beat}</p>;
}

function show() {
  render(
    <MotionSwitch>
      <PauseButton what="the loops" />
      <Loop />
    </MotionSwitch>,
  );
}

function pass(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

function hideTab(hidden: boolean) {
  vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
  fireEvent(document, new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
  preferReducedMotion(false);
});

it("runs, pauses and goes on where it was", () => {
  show();
  pass(300);
  expect(screen.getByText("Beat 3")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Pause the loops" }));
  pass(1000);
  expect(screen.getByText("Beat 3")).toBeVisible();
  expect(vi.getTimerCount()).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Play the loops" }));
  pass(100);
  expect(screen.getByText("Beat 4")).toBeVisible();
});

it("has no timer while its tab is hidden", () => {
  show();
  hideTab(true);
  expect(vi.getTimerCount()).toBe(0);
  hideTab(false);
  pass(100);
  expect(screen.getByText("Beat 1")).toBeVisible();
});

it("has no timer while nobody can see it", () => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe = () => undefined;
      disconnect = () => undefined;
    },
  );
  show();
  expect(vi.getTimerCount()).toBe(0);
});

it("shows the finished picture and no button if the visitor prefers no motion", () => {
  preferReducedMotion(true);
  show();
  expect(screen.getByText("Beat 7")).toBeVisible();
  expect(vi.getTimerCount()).toBe(0);
  expect(screen.queryByRole("button")).toBeNull();
});
