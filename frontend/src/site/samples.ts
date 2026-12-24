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
      "The estimate is already high",
      "Beat in 6 of the last 8",
      "The outlook got vaguer",
    ],
    answers: [77, 50, 86, 60, 69],
    around: 68,
  },
  {
    name: "Sample Chemicals",
    talk: ["Energy got cheaper", "Fewer new orders", "Costs came down", "Prices are falling"],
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
  estimate: string;
  reported: string;
  beat: boolean;
  verdict: string;
}

export const MOVES: [Move, Move] = [
  {
    name: "Sample Software",
    talk: [
      "Orders grew 9%",
      "The estimate is already high",
      "Beat in 6 of the last 8",
      "The outlook got vaguer",
    ],
    judges: [50, 60, 69, 77, 86],
    estimate: "€1.45",
    reported: "€1.52",
    beat: true,
    verdict: "It beat. Right call.",
  },
  {
    name: "Sample Motors",
    talk: ["Prices held up", "Fewer new orders", "Costs came down", "Weak sales in China"],
    judges: [62, 68, 71, 74, 80],
    estimate: "€2.10",
    reported: "€1.94",
    beat: false,
    verdict: "It missed. Wrong call, and it stays.",
  },
];

export interface Call {
  name: string;
  chance: number;
  beat: boolean;
}

export const CALLS: Call[] = [
  { name: "Sample Software", chance: 78, beat: true },
  { name: "Sample Motors", chance: 71, beat: false },
  { name: "Sample Chemicals", chance: 34, beat: false },
  { name: "Sample Retail", chance: 55, beat: true },
];

/** "Missed" is about the company. Whether we were right is another matter. */
export function verdict({ chance, beat }: Call): "Right call." | "Barely right." | "Wrong call." {
  if (chance >= 50 !== beat) return "Wrong call.";
  return Math.abs(chance - 50) < 8 ? "Barely right." : "Right call.";
}
