import { expect, it } from "vitest";
import { ApiError } from "../api/request";
import type { Refusal, Refused } from "../api/types";
import { listedForecast, listedResult, priceQuestion, priceResult } from "../test/prices";
import { counted, deed, gapText, problemOf, standing, stateNow, verdict } from "./words";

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

const refused = (code: Refusal, facts: Partial<Refused> = {}) =>
  new ApiError("The sentence of the service", 409, false, { detail: "", code, ...facts });
const CLOSE = { last_close: "418.6300", last_close_day: "2026-12-11", currency: "USD" };

it.each<[Refusal, Partial<Refused>, RegExp, boolean?]>([
  ["no_company", {}, /not in the app any more/],
  ["no_source", {}, /No closing price of Sample Inc is stored yet/, true],
  ["no_close", {}, /No closing price of Sample Inc is stored yet/, true],
  ["close_too_old", CLOSE, /is from 11 December 2026\. That is too old/, true],
  ["close_too_old", {}, /price of Sample Inc is too old: it has to be/, true],
  ["other_currency", { ...CLOSE, currency: "CHF" }, /is stored in CHF, but/],
  ["outside_calendar", {}, /not known that far ahead/],
  ["no_trading_day", {}, /does not trade on this day/],
  ["too_near", {}, /too near/],
  ["too_far", {}, /too far ahead/],
  ["level_too_far", CLOSE, /the last close, which was \$418\.63 on 11 December 2026\. Is the decimal point/],
  ["level_too_far", {}, /the last close\. Is the decimal point/],
  ["asked_already", { question_id: 41 }, /asked already/],
  ["terms_changed", {}, /has changed since you looked/],
  ["deadline_passed", {}, /too late to lock/, true],
])("explains %s with %o", (code, facts, text, needsPrices) => {
  const problem = problemOf(refused(code, facts), "Sample Inc");
  expect(problem.text).toMatch(text);
  expect(problem.text).not.toMatch(/\d{4}-\d\d|sentence of the service/);
  expect(problem.needsPrices).toBe(needsPrices);
  expect(problem.same).toBe(facts.question_id);
});

it("shows the sentence of the service for a word that it does not know", () => {
  expect(problemOf(refused("brand_new" as Refusal), "Sample Inc").text).toBe("The sentence of the service.");
  expect(problemOf(new ApiError("Something else", 409), "Sample Inc").text).toBe("Something else.");
});

it.each([
  [listedForecast({ call: "right" }), listedResult(), "Right"],
  [listedForecast({ call: "wrong" }), listedResult(), "Wrong"],
  [listedForecast({ call: "no_call" }), listedResult(), "No call"],
  [null, listedResult(), "No forecast"],
  [listedForecast(), listedResult({ answer: null, currency: "EUR" }), "Closed in another currency"],
])("says what came of a question: %#", (forecast, result, text) => {
  expect(verdict({ forecast, result })).toBe(text);
});
