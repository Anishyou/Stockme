import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

/** What jsdom does not have. Elements count as seen as soon as they are watched. */
class Watcher {
  readonly changed: (entries: object[]) => void;

  constructor(changed: (entries: object[]) => void) {
    this.changed = changed;
  }

  observe() {
    this.changed([{ isIntersecting: true, contentRect: { width: 960 } }]);
  }

  disconnect() {
    // Nothing to let go of
  }
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", Watcher);
  vi.stubGlobal("IntersectionObserver", Watcher);
  preferReducedMotion(true);
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  Element.prototype.scrollIntoView = () => undefined;
  window.scrollTo = () => undefined;
  window.history.replaceState(null, "", "/");
  window.sessionStorage.clear();
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

export function preferReducedMotion(matches: boolean) {
  vi.stubGlobal("matchMedia", () => ({
    matches,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}
