import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import page from "../../welcome.html?raw";
import { preferReducedMotion } from "../test/setup";
import { ARGUE, HEADLINE, Hero, REST } from "./Hero";
import { MotionSwitch, PauseButton } from "./motion";
import type Landscape from "./scene/Landscape";
import { timing } from "./scene/lock";

/** Stands in for the canvas, which the tests cannot see */
const scene = vi.hoisted(() => ({ props: undefined as Parameters<typeof Landscape>[0] | undefined }));
vi.mock("./scene/Landscape", async (original) => ({
  ...(await original<typeof import("./scene/Landscape")>()),
  default: (props: Parameters<typeof Landscape>[0]) => {
    scene.props = props;
    return null;
  },
}));

const canvas = (works: boolean) =>
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue((works ? {} : null) as never);

function show() {
  render(
    <MotionSwitch>
      <PauseButton />
      <Hero />
    </MotionSwitch>,
  );
}

const pass = (ms: number) => {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
};
/** The pictures of one lock, one after the other */
const drawLock = (judges = 5) => {
  act(() => {
    for (let s = 0; s < timing(judges).done + 0.1; s += 0.05) {
      scene.props?.story.advance(0.05);
      scene.props?.onFrame?.();
    }
  });
};
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

beforeEach(() => {
  vi.useFakeTimers();
  scene.props = undefined;
  preferReducedMotion(false);
  canvas(true);
});

it("has one headline, and the name of the page says the same", () => {
  show();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(HEADLINE);
  expect(page.toLowerCase()).toContain(`<title>stockme: ${HEADLINE.toLowerCase()}</title>`);
});

it("locks, rests and goes on with the other sample", () => {
  show();
  expect(screen.getByText("10 agents are arguing about Sample Software.")).toBeVisible();
  pass(ARGUE);
  expect(screen.getByText("The judges are answering.")).toBeVisible();
  drawLock();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  pass(REST);
  expect(screen.getByText("10 agents are arguing about Sample Chemicals.")).toBeVisible();
  pass(ARGUE);
  drawLock();
  expect(screen.getByText(/Sample Chemicals is locked at 34%/)).toBeVisible();
});

it("takes another judge before the lock, and no news after it", () => {
  show();
  press("Add a judge");
  expect(screen.getByText("11 agents are arguing about Sample Software.")).toBeVisible();
  expect(scene.props?.story.answers).toHaveLength(6);
  press("Lock the forecast");
  drawLock(6);
  // Six judges have no middle one, so nobody gave this answer.
  expect(screen.getByText(/halfway between the two middle answers/)).toBeVisible();
  press("Throw in late news");
  expect(screen.getByText("Too late. A locked forecast stays as it is.")).toBeVisible();
  press("Replay");
  expect(screen.getByText("10 agents are arguing about Sample Software.")).toBeVisible();
});

it("takes no press while the judges answer", () => {
  show();
  press("Lock the forecast");
  expect(screen.getByRole("button", { name: "Lock the forecast" })).toHaveAttribute("aria-disabled", "true");
  press("Add a judge");
  expect(scene.props?.story.answers).toHaveLength(5);
  expect(screen.getByText("The judges are answering.")).toBeVisible();
});

it("reads the status out after a press, but not each time the loop comes around", () => {
  show();
  pass(ARGUE);
  expect(screen.getByText("The judges are answering.")).toHaveAttribute("aria-live", "off");
  drawLock();
  press("Throw in late news");
  expect(screen.getByText(/Too late/)).toHaveAttribute("aria-live", "polite");
});

it("stands still while it is paused, and a press on the picture plays it again", () => {
  show();
  press("Pause motion");
  expect(scene.props?.running).toBe(false);
  expect(vi.getTimerCount()).toBe(0);
  press("Add a judge");
  expect(scene.props?.running).toBe(true);
});

it("shows the finished picture where a canvas does not work", () => {
  canvas(false);
  show();
  expect(scene.props).toBeUndefined();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Lock the forecast" })).toBeNull();
});

it("shows it as well if drawing turns out to be too slow", () => {
  show();
  act(() => {
    scene.props?.onFail();
  });
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(vi.getTimerCount()).toBe(0);
});

it("shows it to visitors who prefer no motion", () => {
  preferReducedMotion(true);
  show();
  expect(scene.props).toBeUndefined();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});
