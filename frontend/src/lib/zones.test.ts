import { expect, it } from "vitest";
import { isWhole, momentAt, momentsAt, wallTime, zonesToChoose } from "./zones";

const BERLIN = "Europe/Berlin";
const NEW_YORK = "America/New_York";

it.each([
  ["2027-04-22T07:00", BERLIN, "2027-04-22T05:00:00.000Z"],
  ["2027-01-28T07:00", BERLIN, "2027-01-28T06:00:00.000Z"],
  ["2027-01-28T16:05", NEW_YORK, "2027-01-28T21:05:00.000Z"],
  // Two weeks in which only New York has changed its clocks
  ["2027-03-20T16:05", NEW_YORK, "2027-03-20T20:05:00.000Z"],
  ["2027-12-31T23:30", NEW_YORK, "2028-01-01T04:30:00.000Z"],
])("knows when it is %s in %s", (wall, zone, moment) => {
  expect(momentAt(wall, zone)?.toISOString()).toBe(moment);
  expect(wallTime(new Date(moment), zone)).toBe(wall);
});

it("takes the first of two, when the clocks go back", () => {
  expect(momentAt("2027-10-31T02:30", BERLIN)?.toISOString()).toBe("2027-10-31T00:30:00.000Z");
  expect(momentsAt("2027-10-31T02:30", BERLIN)).toHaveLength(2);
  expect(momentsAt("2027-10-31T03:30", BERLIN)).toHaveLength(1);
  expect(momentsAt("2027-11-07T01:30", NEW_YORK)).toHaveLength(2);
});

it.each(["0002-04-22T07:00", "0020-04-22T07:00", "0202-04-22T07:00", "", "20"])(
  "takes %s for a date that is not typed yet",
  (wall) => {
    expect(isWhole(wall)).toBe(false);
    for (const zone of [BERLIN, NEW_YORK]) expect(momentAt(wall, zone)).toBeNull();
  },
);

it("writes early years in four digits, as the field needs them", () => {
  expect(wallTime(new Date("0202-04-22T12:00:00Z"), "UTC")).toBe("0202-04-22T12:00");
});

it("has no moment for an hour that is left out, or for half a date", () => {
  expect(momentAt("2027-03-28T02:30", BERLIN)).toBeNull();
  expect(momentAt("", BERLIN)).toBeNull();
  expect(momentAt("2027-02-30T07:00", BERLIN)).toBeNull();
});

it("offers the visitor's own zone first, and none twice", () => {
  expect(zonesToChoose(BERLIN).map((zone) => zone.label)).toEqual(["Berlin, your own", "New York"]);
  expect(zonesToChoose("America/Los_Angeles").map((zone) => zone.label)).toEqual([
    "America/Los Angeles, your own",
    "Berlin",
    "New York",
  ]);
});
