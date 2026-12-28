import { expect, it } from "vitest";
import { readOnlyPrices, titleOf } from "./pastPrices";

const table = {
  title: "Closing prices of Example AG until 2026-12-23",
  url: "https://eodhd.com/financial-summary/EXA.XETRA",
};

it("writes the day of past prices like every other date", () => {
  expect(titleOf(table)).toBe("Closing prices of Example AG until 23 Dec 2026");
});

it.each([
  { ...table, url: "https://example.com/" },
  { ...table, title: "Closing prices of Example AG until 2026-99-99" },
  { ...table, title: "Example AG until 2026-12-23" },
])("leaves every other title as it is", (document) => {
  expect(titleOf(document)).toBe(document.title);
  expect(readOnlyPrices([document])).toBe(false);
});

it("knows a run that has read nothing else", () => {
  expect(readOnlyPrices([table])).toBe(true);
  expect(readOnlyPrices([])).toBe(false);
  expect(readOnlyPrices([table, { title: "News", url: "https://example.com/" }])).toBe(false);
});
