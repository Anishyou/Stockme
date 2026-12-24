import { useEffect, useState } from "react";
import type { Country } from "../api/types";
import { inGermany, nextHours, placeOf } from "../lib/exchanges";

const MINUTE = 60_000;

function useMinute(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(new Date());
    }, MINUTE);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return now;
}

/**
 * What the time of the lock is worth, before somebody starts a run. Price only knows no more
 * than closing prices, and in trading hours a forecast could know a newer one. Two forecasts
 * are compared if the exchange has neither opened nor closed between their locks.
 */
export function TradingHours({ country, className }: { country: Country; className?: string | undefined }) {
  const now = useMinute();
  const { opens, closes } = nextHours(country, now);
  const place = placeOf(country);
  const shares = country === "US" ? `Shares in ${place}` : `Shares on ${place}`;
  return (
    <p className={className}>
      {opens <= now ? (
        <>
          <strong>
            {place} usually trades right now, until {inGermany(closes)} German time.
          </strong>{" "}
          A forecast that locks before then
        </>
      ) : (
        <>
          <strong>
            {shares} usually trade from {inGermany(opens)} to {inGermany(closes)} German time.
          </strong>{" "}
          A forecast that locks in these hours
        </>
      )}{" "}
      still gets its score. But the Lab leaves it out when it compares with the price
      alone, and compares it only with forecasts that lock in the same trading hours. What counts is the lock at the end
      of the run, not the start.
    </p>
  );
}
