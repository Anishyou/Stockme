import { expect, it } from "vitest";
import type { Country } from "../api/types";
import { inGermany, nextHours } from "./exchanges";

const hours = (country: Country, now: string) => {
  const { opens, closes } = nextHours(country, new Date(now));
  return `${opens.toISOString().slice(0, 10)} ${inGermany(opens)}-${inGermany(closes)}`;
};

it.each<[string, Country, string, string]>([
  ["before the opening", "US", "2027-01-06T10:00:00Z", "2027-01-06 15:30-22:00"],
  ["while it is open", "US", "2027-01-06T20:59:00Z", "2027-01-06 15:30-22:00"],
  ["after the close", "US", "2027-01-06T21:00:00Z", "2027-01-07 15:30-22:00"],
  ["on a Friday evening", "US", "2027-01-08T22:00:00Z", "2027-01-11 15:30-22:00"],
  ["on a Sunday", "DE", "2027-01-10T12:00:00Z", "2027-01-11 09:00-17:35"],
  ["while only New York has summer time", "US", "2027-03-16T10:00:00Z", "2027-03-16 14:30-21:00"],
  ["over the weekend on which it begins there", "US", "2027-03-12T22:00:00Z", "2027-03-15 14:30-21:00"],
  ["in summer", "DE", "2027-07-06T03:00:00Z", "2027-07-06 09:00-17:35"],
])("knows the next trading hours in German time: %s", (_, country, now, wanted) => {
  expect(hours(country, now)).toBe(wanted);
});
