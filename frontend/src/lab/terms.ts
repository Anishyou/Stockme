import type { Topic } from "../api/lab";
import type { Horizon, LeftOut } from "../api/types";
import { count } from "../lib/words";

/** The words that differ between scores about reports and scores about share prices. */
export interface Terms {
  isPrice: boolean;
  /** One thing that was forecast: "event", "question" */
  thing: string;
  /** The same as it is said where the forecast was locked: "report", "question" */
  subject: string;
  /** The forecaster to beat, inside a sentence and by itself */
  base: string;
  baseName: string;
  /** What has to be new for more proof: "season", "month" */
  block: string;
  reasons: Reason[];
}

export interface Reason {
  key: keyof LeftOut;
  name: string;
  why: string;
}

/** From the one that needs a hand to the ones that are as they should be */
const OF_REPORTS: Reason[] = [
  {
    key: "result_missing",
    name: "Result missing",
    why: "The report is out, but nobody has recorded its result.",
  },
  {
    key: "not_reported_yet",
    name: "Not reported yet",
    why: "These wait for the report.",
  },
  {
    key: "locked_late",
    name: "Locked too late",
    why: "The report turned out to be earlier than the lock.",
  },
  {
    key: "time_disputed",
    name: "Report time not clear",
    why: "The source says that the report came before the lock. Its page asks you which time is right.",
  },
  {
    key: "not_first_run",
    name: "Not the first run",
    why: "Of several forecasts of a version for one report, the first counts.",
  },
  {
    key: "does_not_match",
    name: "Does not match",
    why: "The result is on another basis, in another currency or about another index.",
  },
];

const OF_PRICES: Reason[] = [
  {
    key: "result_missing",
    name: "Closing price missing",
    why: "The day is over. The closing price comes by itself, unless the exchange did not trade.",
  },
  {
    key: "not_reported_yet",
    name: "Day still to come",
    why: "These wait for the closing price of their day.",
  },
  {
    key: "locked_late",
    name: "Locked too late",
    why: "The lock came after the deadline.",
  },
  {
    key: "not_first_run",
    name: "Not the first run",
    why: "Of several forecasts of a version for one question, the first counts.",
  },
  {
    key: "does_not_match",
    name: "Does not match",
    why: "The closing price is in another currency.",
  },
];

const ABOUT_REPORTS: Terms = {
  isPrice: false,
  thing: "event",
  subject: "report",
  base: "the base rate",
  baseName: "Base rate",
  block: "season",
  reasons: OF_REPORTS,
};

/** Questions whose days are close together say the same twice. So the service counts these. */
const BLOCKS: Record<Horizon, string> = {
  week: "calendar month",
  month: "calendar quarter",
  quarter: "calendar year",
};

export const termsOf = ({ question, horizon }: Pick<Topic, "question" | "horizon">): Terms =>
  question === "closes_above"
    ? {
        isPrice: true,
        thing: "question",
        subject: "question",
        base: "price only",
        baseName: "Price only",
        block: BLOCKS[horizon],
        reasons: OF_PRICES,
      }
    : ABOUT_REPORTS;

/** "42 events", "42 questions" */
export const things = (n: number, { thing }: Terms) => count(n, thing);
