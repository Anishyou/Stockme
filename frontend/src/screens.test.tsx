import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { screenAt } from "./screens";
import { serve } from "./test/server";
import { NotFound } from "./ui/NotFound";

it.each(["/runs", "/lab/x", "/%00", "/__proto__", "/constructor"])("knows no page at %s", (path) => {
  expect(screenAt(path)).toBe(NotFound);
});

it("says that there is no such page, and where to go", () => {
  serve({});
  render(<NotFound />);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("There is no such page");
  expect(screen.getByRole("link", { name: "Ask a question" })).toHaveAttribute("href", "/");
});
