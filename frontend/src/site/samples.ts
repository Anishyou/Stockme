import { scatter } from "../lib/scatter";

/** Everything here is invented. No real company stands beside an invented number. */

export interface Scene {
  name: string;
  /** What bull and bear say in turn */
  talk: [string, string, string, string];
  /** What the five judges of the default lineup say, in the order in which they answer */
  answers: number[];
  /** Around this, further judges answer. */
  around: number;
}

export const SCENES: [Scene, Scene] = [
  {
    name: "Sample Software",
    talk: [
      "Orders grew 9%",
      "Much is in the price already",
      "Up 9 of 14 weeks",
      "The outlook got vaguer",
    ],
    answers: [77, 50, 86, 60, 69],
    around: 68,
  },
  {
    name: "Sample Chemicals",
    talk: ["Energy got cheaper", "Fewer new orders", "Costs came down", "Down 4 of 5 weeks"],
    answers: [43, 16, 52, 25, 34],
    around: 35,
  },
];

export const MOST_JUDGES = 25;

/** The answers of any number of judges. The first five stay when others join. */
export function answersOf({ answers, around }: Scene, judges: number): number[] {
  return Array.from(
    { length: judges },
    (_, i) => answers[i] ?? Math.round(around + (scatter(i + 3) - 0.5) * 44),
  );
}

export interface Move {
  name: string;
  /** Bull and bear in turn */
  talk: [string, string, string, string];
  judges: [number, number, number, number, number];
  /** The last close before the question, and the one on the day it is about */
  last: string;
  closed: string;
  yes: boolean;
  verdict: string;
}

export const MOVES: [Move, Move] = [
  {
    name: "Sample Software",
    talk: [
      "Orders grew 9%",
      "Much is in the price already",
      "Up 9 of 14 weeks",
      "The outlook got vaguer",
    ],
    judges: [50, 60, 69, 77, 86],
    last: "$84.20",
    closed: "$87.10",
    yes: true,
    verdict: "It went up. Right call.",
  },
  {
    name: "Sample Motors",
    talk: ["Prices held up", "Fewer new orders", "Costs came down", "Weak sales in China"],
    judges: [62, 68, 71, 74, 80],
    last: "$52.60",
    closed: "$50.90",
    yes: false,
    verdict: "It went down. Wrong call, and it stays.",
  },
];

/** The two things that Stockme asks, and how each of them can end */
export const KINDS = {
  price: {
    asks: "Share price: will it close higher in a week?",
    yes: { end: "Higher", said: "It closed higher." },
    no: { end: "Not higher", said: "It did not." },
  },
  earnings: {
    asks: "Earnings: will it beat the estimate?",
    yes: { end: "Beat", said: "It beat the estimate." },
    no: { end: "Miss", said: "It missed the estimate." },
  },
};

export interface Call {
  /** What we said, in percent */
  chance: number;
  /** Whether it happened */
  yes: boolean;
}

export const CALLS: (Call & { name: string; kind: keyof typeof KINDS })[] = [
  { name: "Sample Software", kind: "price", chance: 78, yes: true },
  { name: "Sample Motors", kind: "price", chance: 71, yes: false },
  { name: "Sample Chemicals", kind: "earnings", chance: 34, yes: false },
  { name: "Sample Retail", kind: "earnings", chance: 55, yes: true },
];

/** What happened is one matter, and whether we were right is another. */
export function verdict({ chance, yes }: Call): "Right call." | "Barely right." | "Wrong call." {
  if (chance >= 50 !== yes) return "Wrong call.";
  return Math.abs(chance - 50) < 8 ? "Barely right." : "Right call.";
}
