import { describe, expect, it } from "vitest";
import { chanceText, isMore, percent, perShare, round, share, usd, usdUp } from "./decimal";

describe("money", () => {
  it.each([
    ["0.42", "$0.42"],
    ["0", "$0.00"],
    ["0.00000000", "$0.00"],
    ["0.00000001", "less than $0.01"],
    ["0.00500000", "$0.01"],
    ["1.005", "$1.01"],
    ["2.675", "$2.68"],
    ["0.99500000", "$1.00"],
    ["12345678901234567.89", "$12345678901234567.89"],
    ["nonsense", "an unknown amount"],
  ])("shows %s as %s", (amount, text) => {
    expect(usd(amount)).toBe(text);
  });

  it("keeps the sign and pads", () => {
    expect(round("-0.055", 2)).toBe("-0.06");
    expect(round("7", 0)).toBe("7");
  });
});

it("rounds chances as people do, not as floating point does", () => {
  expect(percent("0.575")).toBe(58);
  expect(percent("0.69")).toBe(69);
  expect(percent("0.6949999")).toBe(69);
  expect(percent("1")).toBe(100);
});

it("shows earnings per share with at least two digits", () => {
  expect(perShare("1.4500", "EUR")).toBe("€1.45");
  expect(perShare("0.8250", "USD")).toBe("$0.825");
  expect(perShare("-0.3000", "USD")).toBe("-$0.30");
  expect(perShare("3", "CHF")).toBe("3.00 CHF");
});

it("fills a bar between nothing and all", () => {
  expect(share("0.5", "2.00")).toBe(0.25);
  expect(share("3", "2.00")).toBe(1);
  expect(share("1", "0")).toBe(0);
});

it.each([
  ["1.10000000", "$1.10"],
  ["1.10100000", "$1.11"],
  ["0.00000001", "$0.01"],
  ["0.99900001", "$1.00"],
  ["0", "$0.00"],
])("never promises less than %s", (amount, text) => {
  expect(usdUp(amount)).toBe(text);
});

it("compares amounts exactly", () => {
  expect(isMore("2.00000001", "2.00")).toBe(true);
  expect(isMore("2.00000000", "2")).toBe(false);
  expect(isMore("10", "9.5")).toBe(true);
});

it.each([
  ["0.5", "50%"],
  ["0.500000", "50%"],
  // All of these are a call, so none of them may look like a coin flip.
  ["0.503", "50.3%"],
  ["0.4960", "49.6%"],
  ["0.4951", "49.5%"],
  ["0.4999", "49.99%"],
  ["0.50004", "50.004%"],
  ["0.499999", "49.9999%"],
  ["0.494", "49%"],
  ["0.506", "51%"],
  ["0.69", "69%"],
  // The sentences of the API round in the same way, see backend/tests/test_who_says_what.py.
  ["0.625", "63%"],
  ["0.605", "61%"],
  ["0.495", "49.5%"],
  ["0.505", "51%"],
  ["1", "100%"],
  ["0.004", "0%"],
])("writes a chance of %s as %s", (chance, text) => {
  expect(chanceText(chance)).toBe(text);
});
