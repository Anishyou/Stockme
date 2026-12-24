import { useEffect, useState } from "react";

/** Browsers count no further than this, which is 24.8 days. */
const LONGEST_TIMER = 2 ** 31 - 1;

/**
 * Turns true at the moment itself, so that nobody has to load the page again. Timers stand
 * still while a computer sleeps, so the clock is read again on each visit and each new answer.
 */
export function useHasPassed(moment: string | undefined, visits: string, answer: unknown): boolean {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (moment === undefined) return;
    let timer: ReturnType<typeof setTimeout>;
    const look = () => {
      setNow(Date.now());
      const left = new Date(moment).getTime() - Date.now();
      if (left > 0) timer = setTimeout(look, Math.min(left, LONGEST_TIMER));
    };
    timer = setTimeout(look, 0);
    return () => {
      clearTimeout(timer);
    };
  }, [moment, visits, answer]);
  return moment !== undefined && new Date(moment).getTime() <= now;
}
