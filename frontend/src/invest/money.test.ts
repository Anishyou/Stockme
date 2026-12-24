import { expect, it } from "vitest";
import {
  change,
  changeOf,
  euro,
  historyOf,
  holdingsOf,
  mayLose,
  planFor,
  readAmount,
  sizeOf,
  worstStretch,
  type Answers,
  type Setup,
} from "./money";
import { LIMITS, SAMPLES } from "./samples";

const AMOUNTS = [1_000, 1_001, 1_237, 9_999, 10_000, 33_333, 987_654, 999_999, 1_000_000];
const SETUPS: Setup[] = (["short", "long"] as const).flatMap((style) =>
  LIMITS.flatMap((limit) => AMOUNTS.map((amount) => ({ amount, style, limit }))),
);
const sum = (numbers: number[]) => numbers.reduce((a, b) => a + b, 0);

it.each([
  ["10000", 10_000],
  [" 2500 ", 2_500],
  ["€1000", 1_000],
  ["1000 EUR", 1_000],
  ["5000,00", 5_000],
  ["+5000", 5_000],
  ["0010000", 10_000],
  ["1000000", 1_000_000],
])("takes %s", (typed, amount) => {
  expect(readAmount(typed)).toEqual({ amount });
});

it.each([
  ["", /Type an amount/],
  ["0", /at least €1,000/],
  ["999", /at least €1,000/],
  ["-5000", /at least €1,000/],
  ["−5000", /at least €1,000/],
  ["1000001", /ends at €1,000,000/],
  ["9".repeat(400), /Write only the number/],
  ["9".repeat(200), /ends at €1,000,000/],
  ["ten thousand", /Write only the number/],
  ["1e5", /Write only the number/],
  ["Infinity", /Write only the number/],
  ["NaN", /Write only the number/],
  ["10,000", /For thousands, write 10000\./],
  ["10.000", /For thousands, write 10000\./],
  ["1.000.000", /without signs between the thousands/],
  ["10 000", /without signs between the thousands/],
  ["1234,50", /Whole euros only/],
  [",", /Write only the number/],
])("does not take %s", (typed, problem) => {
  expect(readAmount(typed)).toEqual({ problem: expect.stringMatching(problem) as string });
});

it("splits all of the money, to the euro", () => {
  for (const setup of SETUPS) {
    const { picks, cash, cashPercent } = planFor(setup);
    expect(sum(picks.map(({ paid }) => paid)) + cash).toBe(setup.amount);
    expect(sum(picks.map(({ percent }) => percent)) + cashPercent).toBe(100);
    for (const { paid } of picks) expect(Number.isInteger(paid) && paid > 0).toBe(true);
    expect(cash).toBeGreaterThan(0);
  }
});

it("keeps more in cash the less may be lost", () => {
  for (const style of ["short", "long"] as const) {
    const cash = LIMITS.map((limit) => planFor({ amount: 10_000, style, limit }).cash);
    expect(cash).toEqual([...cash].sort((a, b) => b - a));
  }
});

it("adds up after every answer, and the total does not change by them", () => {
  const answers: Answers[] = [{}, { sell: "yes" }, { buy: "yes" }, { sell: "yes", buy: "yes" }];
  for (const setup of SETUPS) {
    const end = historyOf(setup).agents.at(-1) ?? NaN;
    for (const given of answers) {
      const { held, sold, cash, total } = holdingsOf(setup, given);
      expect(sum(held.map(({ now }) => now)) + cash).toBe(total);
      expect(total).toBe(end);
      expect(sum([...held, ...sold].map(({ now, paid }) => now - paid))).toBe(total - setup.amount);
      expect(cash).toBeGreaterThanOrEqual(0);
    }
  }
});

it("changes nothing after a no", () => {
  const setup: Setup = { amount: 10_000, style: "long", limit: 10 };
  expect(holdingsOf(setup, { sell: "no", buy: "no" })).toEqual(holdingsOf(setup, {}));
});

it("sells for what the position is worth", () => {
  const setup: Setup = { amount: 10_000, style: "long", limit: 10 };
  const [sell] = SAMPLES.long.orders;
  if (!sell) throw new Error("No order");
  const before = holdingsOf(setup, {});
  const after = holdingsOf(setup, { sell: "yes" });
  expect(after.cash - before.cash).toBe(sizeOf(sell, setup));
  expect(after.held.map(({ name }) => name)).not.toContain(sell.name);
  expect(after.sold.map(({ name }) => name)).toContain(sell.name);
});

it("has samples that fit together", () => {
  for (const { picks, index, length, orders } of Object.values(SAMPLES)) {
    for (const prices of [index, ...picks.map((pick) => pick.prices)]) {
      expect(prices).toHaveLength(length + 1);
      expect(prices[0]).toBe(1000);
    }
    for (const { name, kind } of orders) {
      const pick = picks.find((p) => p.name === name);
      expect(pick !== undefined && pick.sold === undefined).toBe(kind === "sell");
    }
  }
});

it("shows a bad stretch in every sample, and none that goes past the limit", () => {
  for (const setup of SETUPS) {
    const { agents } = historyOf(setup);
    expect(worstStretch(agents).loss).toBeLessThan(0);
    expect(Math.min(...agents)).toBeLessThan(setup.amount);
    expect(Math.min(...agents)).toBeGreaterThan(setup.amount - mayLose(setup));
  }
});

it("does not let the agents win every time", () => {
  const leads = SETUPS.map((setup) => {
    const { agents, index } = historyOf(setup);
    return (agents.at(-1) ?? 0) - (index.at(-1) ?? 0);
  });
  expect(leads.some((lead) => lead < 0)).toBe(true);
  expect(leads.some((lead) => lead > 0)).toBe(true);
});

it("finds the largest fall in percent", () => {
  expect(worstStretch([100, 80, 200, 170, 210])).toEqual({ from: 0, to: 1, loss: -20, high: 100 });
  expect(worstStretch([100, 110, 90, 95, 120])).toEqual({ from: 1, to: 2, loss: -20, high: 110 });
  expect(worstStretch([100, 100, 120]).loss).toBe(0);
});

it("writes gains and losses alike", () => {
  expect([euro(1234567), euro(-5), euro(0)]).toEqual(["€1,234,567", "−€5", "€0"]);
  expect([change(120), change(-120), change(0)]).toEqual(["+€120", "−€120", "€0"]);
  expect([changeOf(3, 100), changeOf(-3, 100), changeOf(-1, 10_000)]).toEqual(["+3.0%", "−3.0%", "0.0%"]);
});
