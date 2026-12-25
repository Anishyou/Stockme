import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import page from "../../welcome.html?raw";
import { preferReducedMotion } from "../test/setup";
import { ARGUE, Hero, REST } from "./Hero";
import css from "./Hero.module.css";
import { MotionSwitch, PauseButton } from "./motion";
import { MOST_JUDGES } from "./samples";
import type Landscape from "./scene/Landscape";
import { timing } from "./scene/lock";
import { WORDS } from "./words";

/** Stands in for the canvas, which the tests cannot see */
const scene = vi.hoisted(() => ({
  props: undefined as Parameters<typeof Landscape>[0] | undefined,
}));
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
/** One press, by key (0 clicks) or as the first or second click of a double click */
const press = (name: string, detail = 0) => {
  fireEvent.click(screen.getByRole("button", { name }), { detail });
};

beforeEach(() => {
  vi.useFakeTimers();
  scene.props = undefined;
  preferReducedMotion(false);
  canvas(true);
});

it("has one headline, and the name of the page says the same", () => {
  show();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(WORDS.headline);
  expect(page.toLowerCase()).toContain(`<title>stockme: ${WORDS.headline.toLowerCase()}</title>`);
  expect(page).toContain(`<h1>${WORDS.headline}</h1>`);
});

it("locks, rests and goes on with the other sample", () => {
  show();
  expect(screen.getByText("11 agents are arguing about Sample Software.")).toBeVisible();
  pass(ARGUE);
  expect(screen.getByText("The judges are answering.")).toBeVisible();
  drawLock();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  pass(REST);
  expect(screen.getByText("11 agents are arguing about Sample Chemicals.")).toBeVisible();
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
  expect(screen.getByText("11 agents are arguing about Sample Software.")).toBeVisible();
});

it("takes no press while the judges answer", () => {
  show();
  press("Lock the forecast");
  expect(screen.getByRole("button", { name: "Lock the forecast" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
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

it("ignores the second click of a double click, which would press the next button", () => {
  show();
  press("Lock the forecast");
  drawLock();
  press("Replay", 1);
  press("Lock the forecast", 2);
  expect(screen.getByText("11 agents are arguing about Sample Software.")).toBeVisible();
  // Nobody has to wait between two judges, because that button keeps its words.
  press("Add a judge", 1);
  pass(500);
  press("Add a judge", 2);
  press("Add a judge", 3);
  expect(scene.props?.story.answers).toHaveLength(8);
});

it("never swallows a key or a single click, however quick", () => {
  show();
  press("Lock the forecast");
  drawLock();
  press("Replay");
  press("Add a judge");
  expect(scene.props?.story.answers).toHaveLength(6);
  press("Lock the forecast", 1);
  expect(screen.getByText("The judges are answering.")).toBeVisible();
});

const tooSlow = () => {
  act(() => {
    scene.props?.onFail();
  });
};

it("shows the finished picture as well if drawing turns out to be too slow", () => {
  show();
  tooSlow();
  expect(
    screen.getByText("Sample Software is locked at 69%. The middle answer counts."),
  ).toHaveAttribute("aria-live", "off");
  expect(vi.getTimerCount()).toBe(0);
});

it("keeps what the visitor chose if drawing gets too slow, and the focus with it", () => {
  show();
  pass(ARGUE);
  drawLock();
  pass(REST);
  screen.getByRole("button", { name: "Add a judge" }).focus();
  press("Add a judge");
  press("Add a judge");
  tooSlow();
  const status = screen.getByText(/^Too slow to move here. Sample Chemicals is locked/);
  expect(status).toHaveFocus();
  // The focus reads it out, so it is not said a second time.
  expect(status).toHaveAttribute("aria-live", "off");
  expect(screen.queryByRole("button", { name: "Add a judge" })).toBeNull();
});

it("says once that it stands still if the visitor has moved on", () => {
  show();
  press("Add a judge");
  const status = screen.getByText("11 agents are arguing about Sample Software.");
  screen.getByRole("button", { name: "Pause motion" }).focus();
  tooSlow();
  // The same element, because a new one would not be read out.
  expect(screen.getByText(/^Too slow to move here/)).toBe(status);
  expect(status).toHaveAttribute("aria-live", "polite");
  expect(screen.getByRole("button", { name: "Pause motion" })).toHaveFocus();
});

it("counts judges that come faster than the picture is drawn, up to the limit", () => {
  show();
  const button = screen.getByRole("button", { name: "Add a judge" });
  act(() => {
    // Both before React has drawn the first one
    button.click();
    button.click();
  });
  expect(scene.props?.story.answers).toHaveLength(7);
  expect(screen.getByText("12 agents are arguing about Sample Software.")).toBeVisible();
  act(() => {
    for (let i = 0; i < 40; i++) button.click();
  });
  expect(scene.props?.story.answers).toHaveLength(MOST_JUDGES);
  expect(screen.getByText("30 agents are arguing about Sample Software.")).toBeVisible();
  expect(button).toHaveAttribute("aria-disabled", "true");
});

it("keeps the focus if the visitor turns motion off meanwhile", () => {
  let changed = (): void => undefined;
  const media = {
    matches: false,
    addEventListener: (_: string, act: () => void) => {
      const before = changed;
      changed = () => {
        before();
        act();
      };
    },
    removeEventListener: () => undefined,
  };
  vi.stubGlobal("matchMedia", () => media);
  show();
  screen.getByRole("button", { name: "Lock the forecast" }).focus();
  media.matches = true;
  act(() => {
    changed();
  });
  expect(screen.getByText(/^Sample Software is locked at 69%/)).toHaveFocus();
});

it.each([
  [899, true],
  [900, false],
])("puts the words where the lines leave room, in a panel of %i pixels", (width, narrow) => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(width);
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(600);
  Range.prototype.getBoundingClientRect = () => ({ right: 0 }) as DOMRect;
  show();
  expect(scene.props?.view.narrow).toBe(narrow);
  expect(screen.getByText(WORDS.card).closest(`.${css.narrow}`) !== null).toBe(narrow);
});

it("shows it to visitors who prefer no motion", () => {
  preferReducedMotion(true);
  show();
  expect(scene.props).toBeUndefined();
  expect(screen.getByText(/Sample Software is locked at 69%/)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});
