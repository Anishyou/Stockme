import { scatter } from "../lib/scatter";

/**
 * Everything here is invented: companies, reasons, chances, prices and how the money is split.
 * No real name stands beside any of it.
 */

export type Style = "short" | "long";

/** The largest acceptable loss, in percent of the money put in */
export const LIMITS = [5, 10, 20] as const;
export type Limit = (typeof LIMITS)[number];

export interface Forecast {
  /** What the chance is about, after "69%" */
  claim: string;
  judges: [number, number, number, number, number];
  bull: string;
  bear: string;
}

export interface Pick {
  name: string;
  why: string;
  forecast: Forecast;
  /** Percent of the money, for each limit */
  part: Record<Limit, number>;
  /** The price at each moment. It starts at 1000. */
  prices: number[];
  /** The moment of the sale, if it was sold on the way. From then on the price stands still. */
  sold?: number;
}

export interface Order {
  id: string;
  kind: "sell" | "buy";
  name: string;
  why: string;
  /** Percent of the money put in. A sale is always of all there is. */
  part?: number;
}

export interface Sample {
  unit: "Week" | "Day";
  length: number;
  later: string;
  picks: Pick[];
  index: number[];
  orders: Order[];
}

type Knot = [moment: number, price: number];

/** A line through the given points that jitters between them. */
function path(seed: number, length: number, wobble: number, knots: Knot[]): number[] {
  return Array.from({ length: length + 1 }, (_, moment) => {
    const after = knots.findIndex(([at]) => at >= moment);
    const to = knots[after] ?? knots.at(-1);
    const from = knots[after - 1] ?? to;
    if (!to || !from) return 1000;
    if (after === -1 || to[0] === moment || from === to) return to[1];
    const way = (moment - from[0]) / (to[0] - from[0]);
    const jitter = (scatter(seed * 100 + moment) - 0.5) * wobble;
    return Math.round(from[1] + (to[1] - from[1]) * way + jitter);
  });
}

const BEATS_ESTIMATE = "likely to beat the next estimate";
const BEATS_INDEX = "likely to beat its index after its report";

const LONG = 52;
const SHORT = 60;

export const SAMPLES: Record<Style, Sample> = {
  long: {
    unit: "Week",
    length: LONG,
    later: "One year later",
    index: path(1, LONG, 22, [[0, 1000], [12, 1045], [21, 965], [34, 1030], [52, 1064]]),
    picks: [
      {
        name: "Sample Software",
        why: "More customers pay every month, so its sales are steadier.",
        forecast: {
          claim: BEATS_ESTIMATE,
          judges: [58, 64, 69, 70, 72],
          bull: "Orders grew 9%",
          bear: "The outlook got vaguer",
        },
        part: { 5: 15, 10: 22, 20: 26 },
        prices: path(2, LONG, 34, [[0, 1000], [11, 1090], [20, 940], [35, 1080], [52, 1170]]),
      },
      {
        name: "Sample Health",
        why: "Nobody else may sell its main product for years.",
        forecast: {
          claim: BEATS_ESTIMATE,
          judges: [55, 61, 66, 67, 74],
          bull: "Two new products are out",
          bear: "Research costs are rising",
        },
        part: { 5: 12, 10: 18, 20: 21 },
        prices: path(3, LONG, 26, [[0, 1000], [13, 1020], [22, 900], [36, 960], [52, 1030]]),
      },
      {
        name: "Sample Foods",
        why: "It raised its prices, and its buyers stayed.",
        forecast: {
          claim: BEATS_ESTIMATE,
          judges: [57, 60, 63, 65, 66],
          bull: "Costs for energy came down",
          bear: "Cheaper brands are growing",
        },
        part: { 5: 10, 10: 14, 20: 17 },
        prices: path(4, LONG, 16, [[0, 1000], [10, 1010], [24, 970], [52, 1060]]),
      },
      {
        name: "Sample Logistics",
        why: "Its costs fell two quarters in a row.",
        forecast: {
          claim: BEATS_ESTIMATE,
          judges: [49, 58, 61, 64, 68],
          bull: "A large contract was renewed",
          bear: "It ships fewer parcels",
        },
        part: { 5: 8, 10: 12, 20: 15 },
        prices: path(5, LONG, 30, [[0, 1000], [12, 1060], [21, 880], [38, 940], [52, 960]]),
      },
      {
        name: "Sample Motors",
        why: "Its new models sell well.",
        forecast: {
          claim: BEATS_ESTIMATE,
          judges: [46, 52, 58, 62, 71],
          bull: "Prices held up",
          bear: "Fewer new orders",
        },
        part: { 5: 5, 10: 9, 20: 11 },
        prices: path(6, LONG, 34, [[0, 1000], [9, 1050], [22, 840], [34, 890], [52, 820]]),
      },
    ],
    orders: [
      {
        id: "sell",
        kind: "sell",
        name: "Sample Motors",
        why: "It missed the estimate twice. The judges went from 58% down to 41%.",
      },
      {
        id: "buy",
        kind: "buy",
        name: "Sample Energy",
        why: "The judges give it 64% to beat the next estimate.",
        part: 5,
      },
    ],
  },
  short: {
    unit: "Day",
    length: SHORT,
    later: "60 trading days later",
    index: path(11, SHORT, 14, [[0, 1000], [20, 1015], [33, 975], [60, 1012]]),
    picks: [
      {
        name: "Sample Retail",
        why: "Its shops were full, but the estimate has hardly moved.",
        forecast: {
          claim: BEATS_INDEX,
          judges: [59, 62, 64, 66, 73],
          bull: "Visitors are up 6%",
          bear: "It sold a lot at a discount",
        },
        part: { 5: 12, 10: 18, 20: 24 },
        prices: path(12, SHORT, 22, [[0, 1000], [14, 1085]]),
        sold: 14,
      },
      {
        name: "Sample Software",
        why: "Orders grew faster than the market expects.",
        forecast: {
          claim: BEATS_INDEX,
          judges: [51, 57, 61, 63, 65],
          bull: "Orders grew 9%",
          bear: "The price has already risen",
        },
        part: { 5: 10, 10: 15, 20: 20 },
        prices: path(13, SHORT, 30, [[0, 1000], [18, 1020], [34, 880], [45, 990], [60, 1090]]),
      },
      {
        name: "Sample Chemicals",
        why: "Its raw materials got cheaper.",
        forecast: {
          claim: BEATS_INDEX,
          judges: [48, 55, 59, 60, 67],
          bull: "Gas costs fell",
          bear: "Its customers order less",
        },
        part: { 5: 8, 10: 12, 20: 16 },
        prices: path(14, SHORT, 20, [[0, 1000], [12, 980], [26, 905]]),
        sold: 26,
      },
      {
        name: "Sample Bank",
        why: "Few of its loans went bad this quarter.",
        forecast: {
          claim: BEATS_INDEX,
          judges: [50, 54, 57, 58, 62],
          bull: "More income from interest",
          bear: "New rules could cost it money",
        },
        part: { 5: 6, 10: 9, 20: 12 },
        prices: path(15, SHORT, 16, [[0, 1000], [20, 1030], [32, 970], [38, 1040]]),
        sold: 38,
      },
      {
        name: "Sample Motors",
        why: "Its new models sell well.",
        forecast: {
          claim: BEATS_INDEX,
          judges: [44, 52, 55, 59, 61],
          bull: "Prices held up",
          bear: "Fewer new orders",
        },
        part: { 5: 4, 10: 6, 20: 8 },
        prices: path(16, SHORT, 20, [[0, 1000], [25, 1010], [36, 900], [60, 970]]),
      },
    ],
    orders: [
      {
        id: "sell",
        kind: "sell",
        name: "Sample Software",
        why: "Its report is out, so the reason to hold it is gone.",
      },
      {
        id: "buy",
        kind: "buy",
        name: "Sample Energy",
        why: "It reports tomorrow. The judges give it 62% to beat its index after that.",
        part: 5,
      },
    ],
  },
};
