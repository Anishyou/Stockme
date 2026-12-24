import type { Market } from "../api/types";
import { useRun } from "../run/useRun";
import type { Counting } from "./versions";

/** What the outside market said right after this lock. It can come some seconds later. */
export function useMarketPrice(asked: Counting | undefined): { market: Market | null; gaveUp: boolean } {
  const waits = asked?.forecast.market?.status === "fetching";
  const { run: newer, gaveUp } = useRun(waits ? asked.run.id : null);
  const market =
    newer?.forecasts.find((forecast) => forecast.market)?.market ?? asked?.forecast.market ?? null;
  return { market, gaveUp };
}
