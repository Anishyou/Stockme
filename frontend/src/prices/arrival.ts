import type { Source } from "../api/types";

/**
 * How the closing price of a day gets here: by itself, only when somebody collects it, or not at
 * all, because its source is not connected. While that is not known, nothing is promised.
 */
export type Arrival = "unknown" | "itself" | "collected" | "not connected";

export function arrivalOf(sources: Source[] | null): Arrival {
  if (!sources) return "unknown";
  const prices = sources.find((source) => source.name === "eodhd-prices" && source.usable);
  if (!prices) return "not connected";
  return prices.daily ? "itself" : "collected";
}

/** Whether closing prices can arrive at all */
export const hasPrices = (sources: Source[]) => arrivalOf(sources) !== "not connected";

/** Completes "The closing price of that day", or "It" */
export const COMES: Record<Arrival, string> = {
  unknown: "follows",
  itself: "comes by itself",
  collected: "comes when prices are collected the next time",
  "not connected": "comes once closing prices are connected. They are not at the moment",
};
