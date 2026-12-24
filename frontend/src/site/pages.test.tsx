import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Next } from "./Next";
import { KINDS, verdict } from "./samples";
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
  // Word by word, because "goes up" beside "Surely up" would read like UPS.
  const words = [...document.querySelectorAll("body *")].flatMap(({ childNodes }) =>
    [...childNodes].filter(({ nodeType }) => nodeType === Node.TEXT_NODE),
  );
  expect(words.length).toBeGreaterThan(50);
  expect(words.map(({ textContent }) => textContent).join(" ")).not.toMatch(COVERED);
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

it("asks about share prices, and says that the agents forecast earnings as well", () => {
  render(<Welcome />);
  expect(
    screen.getByText(/also forecast whether a company beats its earnings estimate/),
  ).toBeVisible();
  for (const { asks } of Object.values(KINDS)) expect(screen.getAllByText(asks)).toHaveLength(2);
});

it("shows a wrong call beside the right ones", () => {
  render(<Welcome />);
  expect(screen.getByRole("img", { name: "Forecast 71 percent, result not higher" })).toBeVisible();
  expect(screen.getByText("Wrong call.")).toBeVisible();
});

it("calls a forecast wrong if it was on the other side, not if the answer was no", () => {
  expect(verdict({ chance: 71, yes: false })).toBe("Wrong call.");
  expect(verdict({ chance: 34, yes: false })).toBe("Right call.");
  expect(verdict({ chance: 55, yes: true })).toBe("Barely right.");
  expect(verdict({ chance: 45, yes: true })).toBe("Wrong call.");
});

it("describes each preview for a screen reader", () => {
  render(<Next />);
  expect(screen.getAllByRole("figure")).toHaveLength(5);
  expect(screen.getByRole("img", { name: /Four models change places/ })).toBeVisible();
});
