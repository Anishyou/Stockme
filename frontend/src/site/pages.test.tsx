import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Next } from "./Next";
import { verdict } from "./samples";
import { Welcome } from "./Welcome";

/** The companies that Stockme really covers, see docs/specs/009-companies.md */
const COVERED =
  /Microsoft|SAP|UPS|United Parcel|DHL|General Motors|Mercedes|Texas Instruments|Infineon|\bDow\b|BASF|Pfizer|Bayer|Verizon|Telekom|Travelers|Allianz|JPMorgan|Deutsche Bank|Columbia|adidas/i;

it.each([
  ["landing page", Welcome],
  ["page of what comes next", Next],
])("the %s says that it shows samples and gives no advice", (_, Page) => {
  render(<Page />);
  const text = document.body.textContent;
  expect(text).toMatch(/Sample data/);
  expect(text).toContain("Not investment advice.");
  expect(text).not.toMatch(COVERED);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Code on GitHub" })).toHaveAttribute(
    "href",
    "https://github.com/Anishyou/Stockme",
  );
});

it("leads into the app and to what comes next", () => {
  render(<Welcome />);
  const leads = (name: string) =>
    new Set(screen.getAllByRole("link", { name }).map((link) => link.getAttribute("href")));
  expect(leads("Open the app")).toEqual(new Set(["/"]));
  expect(leads("Coming next")).toEqual(new Set(["/next"]));
});

it("shows a wrong call beside the right ones", () => {
  render(<Welcome />);
  expect(screen.getByRole("img", { name: "Forecast 71 percent, result miss" })).toBeVisible();
  expect(screen.getByText("Wrong call.")).toBeVisible();
});

it("calls a forecast wrong if it was on the other side, not if the company missed", () => {
  expect(verdict({ name: "", chance: 71, beat: false })).toBe("Wrong call.");
  expect(verdict({ name: "", chance: 34, beat: false })).toBe("Right call.");
  expect(verdict({ name: "", chance: 55, beat: true })).toBe("Barely right.");
  expect(verdict({ name: "", chance: 45, beat: true })).toBe("Wrong call.");
});

it("describes each preview for a screen reader", () => {
  render(<Next />);
  expect(screen.getAllByRole("figure")).toHaveLength(5);
  expect(screen.getByRole("img", { name: /Four models change places/ })).toBeVisible();
});
