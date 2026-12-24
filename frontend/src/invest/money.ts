import { looksLikeThousands, readNumber } from "../lib/typedNumber";
import { SAMPLES, type Limit, type Order, type Pick, type Style } from "./samples";

/**
 * The arithmetic of the preview. All money is in whole euros, so that everything on the page
 * adds up exactly. Nothing here is stored or sent.
 */

export interface Setup {
  amount: number;
  style: Style;
  limit: Limit;
}

export const LEAST = 1_000;
export const MOST = 1_000_000;

const whole = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });

/** "€2,500", "−€180" */
export const euro = (amount: number) =>
  `${amount < 0 ? "−" : ""}€${whole.format(Math.abs(amount))}`;

/** "+€120", "−€180", "€0" */
export const change = (amount: number) => (amount > 0 ? "+" : "") + euro(amount);

/** "+3.0%", "−1.8%", "0.0%" */
export function changeOf(part: number, all: number): string {
  const size = ((Math.abs(part) / all) * 100).toFixed(1);
  return `${size === "0.0" ? "" : part < 0 ? "−" : "+"}${size}%`;
}

/** The amount that somebody typed, or in plain words why it cannot be used */
export function readAmount(typed: string): { amount: number } | { problem: string } {
  const text = typed.replace(/€|\beur\b/gi, "");
  if (looksLikeThousands(text)) {
    return { problem: `For thousands, write ${text.replace(/\D/g, "")}.` };
  }
  const read = readNumber(text, { whole: 300, places: 300 });
  if (read === null) return { problem: `Type an amount from ${euro(LEAST)} to ${euro(MOST)}.` };
  if ("problem" in read) {
    return {
      problem: /\d[.,\s'’]\d/.test(text)
        ? "Write it without signs between the thousands, such as 10000."
        : "Write only the number, such as 10000.",
    };
  }
  const amount = Number(read.value);
  if (amount < LEAST) return { problem: `This sample needs at least ${euro(LEAST)}.` };
  if (amount > MOST) return { problem: `This sample ends at ${euro(MOST)}.` };
  if (/\.\d*[1-9]/.test(read.value)) return { problem: "Whole euros only, such as 10000." };
  return { amount };
}

/** The part of the money that may be lost, rounded down so that it is never more. */
export const mayLose = ({ amount, limit }: Setup) => Math.floor((amount * limit) / 100);

export interface Bought extends Pick {
  percent: number;
  paid: number;
}

export interface Plan {
  picks: Bought[];
  cash: number;
  cashPercent: number;
}

/** What the agents would do with the money. What rounding leaves over stays in cash. */
export function planFor({ amount, style, limit }: Setup): Plan {
  const picks = SAMPLES[style].picks.map((pick) => ({
    ...pick,
    percent: pick.part[limit],
    paid: Math.floor((amount * pick.part[limit]) / 100),
  }));
  return {
    picks,
    cash: amount - picks.reduce((sum, { paid }) => sum + paid, 0),
    cashPercent: 100 - picks.reduce((sum, { percent }) => sum + percent, 0),
  };
}

const worth = ({ paid, prices, sold }: Bought, moment: number) =>
  Math.round((paid * (prices[Math.min(moment, sold ?? moment)] ?? 1000)) / 1000);

export interface Stretch {
  from: number;
  to: number;
  /** Zero or less */
  loss: number;
  high: number;
}

/** The largest fall from a high point to a later low one */
export function worstStretch(values: number[]): Stretch {
  let worst: Stretch = { from: 0, to: 0, loss: 0, high: values[0] ?? 0 };
  let top = 0;
  values.forEach((value, moment) => {
    const high = values[top] ?? value;
    if (value >= high) top = moment;
    // In percent, as everybody means it
    else if ((value - high) / high < worst.loss / worst.high) {
      worst = { from: top, to: moment, loss: value - high, high };
    }
  });
  return worst;
}

export interface History {
  agents: number[];
  index: number[];
}

/** The value at each moment, for the agents and for the same money in an index fund */
export function historyOf(setup: Setup): History {
  const { index, length } = SAMPLES[setup.style];
  const { picks, cash } = planFor(setup);
  return {
    agents: Array.from({ length: length + 1 }, (_, moment) =>
      picks.reduce((sum, pick) => sum + worth(pick, moment), cash),
    ),
    index: index.map((price) => Math.round((setup.amount * price) / 1000)),
  };
}

export type Answer = "yes" | "no";
export type Answers = Partial<Record<string, Answer>>;

export interface Position {
  name: string;
  paid: number;
  /** What it is worth, or what it was sold for */
  now: number;
  note: string | null;
}

export interface Holdings {
  held: Position[];
  sold: Position[];
  cash: number;
  total: number;
}

/** What an order is about, in euros */
export function sizeOf(order: Order, setup: Setup): number {
  if (order.part !== undefined) return Math.floor((setup.amount * order.part) / 100);
  const pick = planFor(setup).picks.find(({ name }) => name === order.name);
  return pick ? worth(pick, SAMPLES[setup.style].length) : 0;
}

/** What there is at the end of the sample, after the orders that got a yes */
export function holdingsOf(setup: Setup, answers: Answers): Holdings {
  const { orders, length, unit } = SAMPLES[setup.style];
  const plan = planFor(setup);
  const approved = orders.filter(({ id }) => answers[id] === "yes");
  const selling = new Set(approved.filter((o) => o.kind === "sell").map((o) => o.name));

  const held: Position[] = [];
  const sold: Position[] = [];
  let { cash } = plan;
  for (const pick of plan.picks) {
    const position = { name: pick.name, paid: pick.paid, now: worth(pick, length) };
    const earlier = pick.sold !== undefined;
    if (earlier || selling.has(pick.name)) {
      const note = earlier ? `${unit} ${pick.sold}` : "Just now, after your yes";
      sold.push({ ...position, note });
      cash += position.now;
    } else held.push({ ...position, note: null });
  }
  for (const order of approved) {
    if (order.kind !== "buy") continue;
    const size = sizeOf(order, setup);
    held.push({ name: order.name, paid: size, now: size, note: "Just now, after your yes" });
    cash -= size;
  }
  return { held, sold, cash, total: held.reduce((sum, { now }) => sum + now, cash) };
}

/** The middle answer counts, as in the real forecasts. */
export const median = (judges: number[]) =>
  [...judges].sort((a, b) => a - b)[Math.floor(judges.length / 2)] ?? 0;
