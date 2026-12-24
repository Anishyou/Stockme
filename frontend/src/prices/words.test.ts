import { expect, it } from "vitest";
import { ApiError } from "../api/request";
import { priceQuestion, priceResult } from "../test/prices";
import { counted, deed, gapText, problemOf, standing, stateNow } from "./words";

const question = priceQuestion({ level: "420.0000" });

it.each([
  ["430.0000", "closed above $420.00", "$10.00"],
  ["410.5000", "closed below $420.00", "$9.50"],
  ["420.0000", "closed at exactly $420.00, which is not above it", ""],
])("says what a close of %s means", (close, did, gap) => {
  expect(deed(question, priceResult({ close }))).toBe(did);
  expect(gapText(question, priceResult({ close }))).toBe(gap);
});

it("compares nothing if the close is in another currency", () => {
  const elsewhere = priceResult({ close: "430.0000", currency: "EUR" });
  expect(deed(question, elsewhere)).toBe("closed at €430.00, which is in another currency than the question");
  expect(gapText(question, elsewhere)).toBe("");
});

it("counts a close after a split in the shares of the question", () => {
  const split = priceResult({ close: "215.2500", shares: "2.0000000000" });
  expect(counted(split)).toBe("430.5000");
  expect(deed(question, split)).toBe("closed above $420.00");
  expect(counted(priceResult({ close: "0.0200", shares: "0.0500000000" }))).toBe("0.0010");
});

it.each([
  ["no_forecast", true, false, "too_late"],
  ["running", true, false, "too_late"],
  ["locked", true, false, "locked"],
  ["locked", true, true, "result_missing"],
  ["result_recorded", true, true, "result_recorded"],
  ["no_forecast", false, false, "no_forecast"],
] as const)("goes on with the clock: %s, late %s, over %s", (state, late, over, now) => {
  expect(stateNow(state, late, over)).toBe(now);
});

it("says what a question waits for", () => {
  expect(standing("locked", { day: "2027-01-25" })).toBe("Waits for 25 January");
  expect(standing("result_missing", { day: "2027-01-25" })).toBe("Waits for the closing price");
});

it.each([
  ["No closing price of Sample Inc is known yet. Collect its data first", /^No closing price of Sample Inc is stored yet/, true],
  ["No source of daily prices is set up, so there is neither a last close nor a result", /is stored yet/, true],
  [
    "The last known close of Sample Inc is from 2026-12-11, which is too old to ask who goes up from here. Collect its data first",
    /is from 11 December 2026\. That is too old/,
    true,
  ],
  ["The deadline of this question has passed, so it can no longer be forecast", /already too late/, true],
  ["The trading days are only known from 2026-01-01 to 2027-12-31, not for 2028-01-03", /only known until 31 December 2027/, undefined],
  ["Between now and the close on 2026-12-28, 2 trading days begin. It has to be 3 to 70", /too near: 2 trading days would begin/, undefined],
  ["Between now and the close on 2027-12-28, 90 trading days begin. It has to be 3 to 70", /too far: 90 trading days/, undefined],
  ["The level is more than 10 times away from the last close, 418.6300 USD on 2026-12-23", /more than 10 times away from the last close, which was \$418\.63 on 23 December 2026/, undefined],
  ["Something new", /^Something new\.$/, undefined],
])("explains a refusal: %s", (refusal, text, needsPrices) => {
  const problem = problemOf(new ApiError(refusal, 409), "Sample Inc");
  expect(problem.text).toMatch(text);
  expect(problem.needsPrices).toBe(needsPrices);
});

it("knows the question that was asked before, and an answer that got lost", () => {
  const same = new ApiError("This question has been asked already. It is number 41", 409);
  expect(problemOf(same, "Sample Inc").same).toBe(41);
  expect(problemOf(new ApiError("No answer", 0), "Sample Inc").text).toMatch(/no question is stored twice/);
});
