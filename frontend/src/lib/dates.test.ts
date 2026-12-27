import { expect, it } from "vitest";
import { showDate, showDay, showMoment, showNear, showWeekday, showWhen } from "./dates";

const local = (text: string) => new Date(text).toISOString();

it("writes every date the same way", () => {
  expect(showDay("2027-01-23")).toBe("23 Jan 2027");
  expect(showWeekday("2027-01-05")).toBe("Tue, 5 Jan 2027");
  expect(showDate(local("2027-09-01T08:05"))).toBe("1 Sep 2027");
  expect(showMoment(local("2027-09-01T08:05"))).toBe("1 Sep 2027, 08:05");
});

it("leaves out the day only for today", () => {
  const now = new Date("2027-04-21T20:00");
  expect(showWhen(local("2027-04-21T18:04"), now)).toBe("at 18:04");
  expect(showWhen(local("2026-04-21T18:04"), now)).toBe("on 21 Apr 2026, 18:04");
});

it("names the year only if it is neither this one nor the next", () => {
  const now = new Date("2026-12-28T20:00");
  expect(showNear(local("2026-12-28T05:30"), now)).toBe("28 Dec, 05:30");
  expect(showNear(local("2027-01-02T05:30"), now)).toBe("2 Jan, 05:30");
  expect(showNear(local("2028-01-02T05:30"), now)).toBe("2 Jan 2028, 05:30");
  expect(showNear(local("2025-12-28T05:30"), now)).toBe("28 Dec 2025, 05:30");
});
