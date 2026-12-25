import { readFileSync } from "node:fs";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ThemeSwitch } from "./ThemeSwitch";

/** The file that index.html loads before everything else */
const THEME = readFileSync("public/theme.js", "utf8");
const heard: [string, EventListenerOrEventListenerObject][] = [];

/** A page that has just loaded. What an earlier page listened to is gone with it. */
function load() {
  for (const [type, listener] of heard.splice(0)) window.removeEventListener(type, listener);
  delete document.documentElement.dataset.theme;
  const listen = window.addEventListener.bind(window);
  const spy = vi.spyOn(window, "addEventListener");
  spy.mockImplementation((type: string, listener: EventListenerOrEventListenerObject) => {
    heard.push([type, listener]);
    listen(type, listener);
  });
  window.eval(THEME);
  spy.mockRestore();
}

const meta = (name: string) => document.querySelector(`meta[name="${name}"]`)?.getAttribute("content");
const shown = () => [document.documentElement.dataset.theme, meta("color-scheme"), meta("theme-color")];
const LIGHT = ["light", "light", "#ffffff"];
const DARK = ["dark", "dark", "#111a2c"];
const button = (name: string) => screen.getByRole("button", { name });

beforeEach(() => {
  localStorage.clear();
  document.head.innerHTML = '<meta name="color-scheme" content=""><meta name="theme-color" content="">';
});
afterEach(() => {
  document.head.innerHTML = "";
});

it("starts light, changes everything at once and remembers it", async () => {
  load();
  expect(shown()).toEqual(LIGHT);
  render(<ThemeSwitch />);
  expect(screen.getByRole("group", { name: "Colours" })).toBeVisible();
  expect(button("Light")).toHaveAttribute("aria-pressed", "true");

  await userEvent.click(button("Dark"));
  expect(shown()).toEqual(DARK);
  expect(button("Dark")).toHaveAttribute("aria-pressed", "true");
  expect(button("Light")).toHaveAttribute("aria-pressed", "false");

  load();
  expect(shown()).toEqual(DARK);
});

it("works without storage, until the page closes", async () => {
  for (const name of ["getItem", "setItem"] as const) {
    vi.spyOn(Storage.prototype, name).mockImplementation(() => {
      throw new DOMException("Not allowed", "SecurityError");
    });
  }
  load();
  expect(shown()).toEqual(LIGHT);
  render(<ThemeSwitch />);
  await userEvent.click(button("Dark"));
  expect(shown()).toEqual(DARK);
  // The browser shows the page again from its memory.
  act(() => void window.dispatchEvent(new Event("pageshow")));
  expect(shown()).toEqual(DARK);
});

it("keeps what could not be stored, until the page closes", async () => {
  load();
  render(<ThemeSwitch />);
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("Full", "QuotaExceededError");
  });
  await userEvent.click(button("Dark"));
  act(() => {
    window.dispatchEvent(new Event("pageshow"));
    window.dispatchEvent(new StorageEvent("storage", { key: "something else" }));
  });
  expect(shown()).toEqual(DARK);
  // A later choice in another tab counts more.
  full.mockRestore();
  localStorage.setItem("stockme-theme", "light");
  act(() => void window.dispatchEvent(new StorageEvent("storage", { key: "stockme-theme" })));
  expect(shown()).toEqual(LIGHT);
});

it("looks again when the browser brings the page back", () => {
  load();
  localStorage.setItem("stockme-theme", "dark");
  window.dispatchEvent(new Event("pageshow"));
  expect(shown()).toEqual(DARK);
});

it("follows a change in another tab", async () => {
  load();
  render(<ThemeSwitch />);
  localStorage.setItem("stockme-theme", "dark");
  window.dispatchEvent(new StorageEvent("storage", { key: "stockme-theme" }));
  expect(shown()).toEqual(DARK);
  expect(await screen.findByRole("button", { name: "Dark", pressed: true })).toBeVisible();
});
