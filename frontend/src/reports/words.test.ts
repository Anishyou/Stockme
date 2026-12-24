import { expect, it } from "vitest";
import { ApiError } from "../api/request";
import type { Forecast } from "../api/types";
import { RIGHT, WRONG, epsResult, indexResult, left, locked, scored } from "../test/reports";
import { barsOf } from "./bars";
import { inWords } from "./useSave";
import { callOf } from "../run/question";
import { change, deed, gapText, outcome } from "./words";

const eps = locked("eps_beat");
const headline = (reported: string | null, scoring: Forecast["scoring"], median = "0.69") => {
  const result = reported === null ? null : epsResult({ reported_eps: reported });
  return outcome("Example AG", { ...eps, median, scoring }, result, "DAX", "We");
};

it("says missed about the company and right or wrong about us", () => {
  expect(headline("1.52", RIGHT)).toBe("We said 69%. Example AG beat. Right call.");
  expect(headline("1.40", WRONG)).toBe("We said 69%. Example AG missed. Wrong call.");
  expect(headline("1.40", RIGHT, "0.3")).toBe("We said 30%. Example AG missed. Right call.");
  expect(headline("1.4500", WRONG)).toBe("We said 69%. Example AG only met the estimate. Wrong call.");
});

it("has no call where there is none", () => {
  expect(headline(null, left("result_missing"))).toBe("We said 69%. The result is still missing.");
  expect(headline("1.52", left("locked_late"))).toBe("We said 69%. It does not count.");
  expect(headline("1.52", left("does_not_match"))).toBe("We said 69%. The result cannot be compared.");
  expect(headline("1.52", scored("no_call"), "0.5")).toBe(
    "We said 50%. Example AG beat. Too close to call, right in the middle.",
  );
});

it.each([
  ["1.40", RIGHT, "0.4960", "missed. Too close to call, 49.6 points short of a sure no."],
  ["1.52", WRONG, "0.4960", "beat. Too close to call, 50.4 points short of a sure yes."],
  ["1.52", RIGHT, "0.55", "beat. Too close to call, 45 points short of a sure yes."],
  ["1.40", WRONG, "0.55", "missed. Too close to call, 55 points short of a sure no."],
  ["1.40", WRONG, "0.56", "missed. Wrong call."],
  ["1.40", RIGHT, "0.44", "missed. Right call."],
])("takes no side after the result where it took none before: %s, %o, %s", (reported, call, median, text) => {
  expect(headline(reported, call, median)).toContain(text);
});

it("leaves the middle open", () => {
  const say = (median: string) => callOf("Example AG", { ...eps, median }, "DAX", null);
  expect(say("0.56")).toBe("Example AG will probably beat the estimate");
  expect(say("0.55")).toBe("Example AG could go either way");
  expect(say("0.45")).toBe("Example AG could go either way");
  expect(say("0.44")).toBe("Example AG will probably not beat the estimate");
});

it("counts the gap exactly", () => {
  const gap = (reported: string, estimate: string, currency = "EUR") =>
    gapText(epsResult({ reported_eps: reported }), estimate, currency);
  expect(gap("1.52", "1.45")).toBe("7 cents");
  expect(gap("1.46", "1.45")).toBe("1 cent");
  expect(gap("-0.10", "0.20")).toBe("30 cents");
  expect(gap("1.4525", "1.45")).toBe("€0.0025");
  expect(gap("3", "1.45")).toBe("€1.55");
  expect(gap("1.52", "1.45", "SEK")).toBe("0.07 SEK");
  expect(gap("1.45", "1.4500")).toBe("");
  expect(gapText(indexResult(), null, "")).toBe("1.6 points");
  expect(gapText(indexResult({ share_change_pct: "1.4" }), null, "")).toBe("1 point");
  expect(gapText(indexResult({ share_change_pct: "-0.7" }), null, "")).toBe("1.1 points");
  expect(deed(indexResult(), null, "DAX")).toBe("fell behind the DAX");
});

it("writes a change with its sign", () => {
  expect([change("3.2500"), change("-1.2000"), change("0.0000"), change("-0.0000")]).toEqual([
    "+3.25%",
    "−1.2%",
    "0%",
    "0%",
  ]);
});

it("draws a loss to the other side of zero", () => {
  expect(barsOf([1, 2])).toEqual([
    { left: 0, width: 50, below: false },
    { left: 0, width: 100, below: false },
  ]);
  expect(barsOf([1, -1])).toEqual([
    { left: 50, width: 50, below: false },
    { left: 0, width: 50, below: true },
  ]);
  expect(barsOf([0, 0]).map((bar) => bar.width)).toEqual([0, 0]);
});

it("names what the API complains about as on the page", () => {
  const say = (text: string) => inWords(new ApiError(text, 422));
  expect(say("isin: String should match pattern '^[A-Z]{2}$'")).toBe(
    "ISIN: this is not written as it should be.",
  );
  expect(say("This event has runs or results, so its basis and currency stay")).toBe(
    "This report has runs or results, so its basis and currency stay.",
  );
  expect(say("This company already has an event for this period")).toBe(
    "This company already has a report for this period.",
  );
});
