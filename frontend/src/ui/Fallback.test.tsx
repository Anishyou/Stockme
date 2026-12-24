import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Fallback } from "./Fallback";

function Broken(): never {
  throw new RangeError("Invalid time value");
}

it("never leaves an empty page, and never shows the fault itself", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(
    <Fallback>
      <Broken />
    </Fallback>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("everything that was stored is still there");
  expect(screen.getByRole("button", { name: "Load the page again" })).toBeVisible();
  expect(document.body).not.toHaveTextContent("Invalid time value");
});

it("stays out of the way of a page that works", () => {
  render(<Fallback>All well</Fallback>);
  expect(screen.getByText("All well")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});
