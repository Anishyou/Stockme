import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { SiteHeader } from "./Frame";

const inWindow = (narrow: boolean) => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: narrow && query.includes("max-width"),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
};
const menu = () => screen.getByRole("button", { name: "Menu" });
const isOpen = () => menu().getAttribute("aria-expanded") === "true";

beforeEach(() => {
  inWindow(true);
});

it("puts the links right after the button, so that Tab leads into the menu", () => {
  render(<SiteHeader page="welcome" />);
  expect(menu().nextElementSibling).toBe(screen.getByRole("navigation"));
});

it("closes the menu on Escape and gives the focus back to its button", () => {
  render(<SiteHeader page="welcome" />);
  fireEvent.click(menu());
  expect(isOpen()).toBe(true);
  const link = screen.getByRole("link", { name: "Track record" });
  link.focus();
  fireEvent.keyDown(link, { key: "Escape" });
  expect(isOpen()).toBe(false);
  expect(menu()).toHaveFocus();
});

it("closes the menu on a tap elsewhere, but not on one inside", () => {
  render(
    <>
      <SiteHeader page="welcome" />
      <main>Page</main>
    </>,
  );
  fireEvent.click(menu());
  fireEvent.pointerDown(screen.getByRole("navigation"));
  expect(isOpen()).toBe(true);
  fireEvent.pointerDown(screen.getByRole("main"));
  expect(isOpen()).toBe(false);
});

it("needs no menu in a wide window, and marks the page one is on", () => {
  inWindow(false);
  render(<SiteHeader page="next" />);
  expect(screen.queryByRole("button", { name: "Menu" })).toBeNull();
  expect(screen.getByRole("link", { name: "Coming next" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("link", { name: "How it works" })).toHaveAttribute(
    "href",
    "/welcome#how",
  );
  expect(screen.getByRole("link", { name: "How it works" })).not.toHaveAttribute("aria-current");
});
