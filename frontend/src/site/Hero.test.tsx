import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { preferReducedMotion } from "../test/setup";
import { Hero } from "./Hero";
import { MotionSwitch } from "./motion";
import type LockScene from "./scene/LockScene";

/** Stands in for the 3D scene, which needs a graphics card */
const scene = vi.hoisted(() => ({
  props: undefined as Parameters<typeof LockScene>[0] | undefined,
  broken: false,
}));
vi.mock("./scene/LockScene", () => ({
  default: (props: Parameters<typeof LockScene>[0]) => {
    if (scene.broken) throw new Error("The code of the scene did not arrive");
    scene.props = props;
    return null;
  },
}));

function withGraphics(works: boolean) {
  const gl = works ? { getExtension: () => null } : null;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(gl as never);
}

async function show() {
  render(
    <MotionSwitch>
      <Hero />
    </MotionSwitch>,
  );
  // The code of the scene arrives.
  await act(async () => {
    await vi.dynamicImportSettled();
  });
}

const pass = (ms: number) => {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
};
const tell = (what: "onReady" | "onLocked" | "onFail") => {
  act(() => {
    scene.props?.[what]();
  });
};
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

beforeEach(() => {
  vi.useFakeTimers();
  scene.props = undefined;
  scene.broken = false;
  preferReducedMotion(false);
  withGraphics(true);
});

it("can be read before the scene is there, and starts only then", async () => {
  await show();
  expect(screen.getByRole("heading", { level: 1 })).toBeVisible();
  expect(vi.getTimerCount()).toBe(0);
  expect(screen.getByRole("button", { name: "Lock the forecast" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
  tell("onReady");
  pass(4200);
  expect(screen.getByText("The judges are answering.")).toBeVisible();
});

it("locks, rests and goes on with the other sample", async () => {
  await show();
  tell("onReady");
  pass(4200);
  expect(scene.props?.phase).toBe("locking");
  tell("onLocked");
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  pass(6500);
  expect(screen.getByText("10 agents are arguing about Sample Chemicals.")).toBeVisible();
  expect(scene.props?.phase).toBe("arguing");
});

it("takes another judge before the lock, and no news after it", async () => {
  await show();
  tell("onReady");
  press("Add a judge");
  expect(screen.getByText("11 agents are arguing about Sample Software.")).toBeVisible();
  expect(scene.props?.answers).toHaveLength(6);
  press("Lock the forecast");
  tell("onLocked");
  // Six judges have no middle one, so nobody gave this answer.
  expect(screen.getByText(/halfway between the two middle answers/)).toBeVisible();
  press("Throw in late news");
  expect(screen.getByText("Too late. A locked forecast stays as it is.")).toBeVisible();
  press("Replay");
  expect(screen.getByText("10 agents are arguing about Sample Software.")).toBeVisible();
});

it("reads the status out after a press, but not each time the loop comes around", async () => {
  await show();
  tell("onReady");
  pass(4200);
  expect(screen.getByText("The judges are answering.")).toHaveAttribute("aria-live", "off");
  tell("onLocked");
  press("Throw in late news");
  expect(screen.getByText(/Too late/)).toHaveAttribute("aria-live", "polite");
});

it("stands still while it is paused", async () => {
  await show();
  tell("onReady");
  press("Pause the scene");
  expect(scene.props?.running).toBe(false);
  expect(vi.getTimerCount()).toBe(0);
});

it("shows the finished picture where 3D does not work", async () => {
  withGraphics(false);
  await show();
  expect(scene.props).toBeUndefined();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows it as well if the scene breaks later", async () => {
  await show();
  tell("onReady");
  tell("onFail");
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(vi.getTimerCount()).toBe(0);
});

it("shows it as well if the code of the scene does not arrive", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  scene.broken = true;
  await show();
  expect(screen.getByRole("heading", { level: 1 })).toBeVisible();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
});

it("does not load the scene for visitors who prefer no motion", async () => {
  preferReducedMotion(true);
  await show();
  expect(scene.props).toBeUndefined();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
});
