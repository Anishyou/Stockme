import { expect, it } from "vitest";
import { EVENT } from "../test/samples";
import { changesTo, type Entered } from "./changes";

const SAME: Entered = { reportAt: null, estimate: "1.45", basis: "ifrs", currency: "EUR" };
const changes = (change: Partial<Entered>, keeps = false) =>
  changesTo(EVENT, { ...SAME, ...change }, keeps);

it("sends nothing that is the same, however it is written", () => {
  expect(changes({})).toEqual({});
  expect(changes({ reportAt: new Date(EVENT.report_at) })).toEqual({});
});

it("sends only the field that changed", () => {
  expect(changes({ estimate: "1.5" })).toEqual({ eps_estimate: "1.5" });
  expect(changes({ estimate: null })).toEqual({ eps_estimate: null });
  expect(changes({ reportAt: new Date("2027-04-23T05:00:00Z") })).toEqual({
    report_at: "2027-04-23T05:00:00.000Z",
  });
  expect(changes({ currency: "USD" })).toEqual({ currency: "USD" });
});

it("sends an unchanged estimate only if it is to outlive its basis", () => {
  expect(changes({ basis: "gaap" }, true)).toEqual({ eps_basis: "gaap", eps_estimate: "1.45" });
  expect(changes({}, true)).toEqual({});
});
