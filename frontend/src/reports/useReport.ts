import { useCallback, useEffect, useState } from "react";
import { listSources } from "../api/reports";
import { afterPause, useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { useRun } from "../run/useRun";
import type { Question } from "../api/types";
import type { Judged } from "./Outcome";
import { newest } from "./results";
import { choose, loadReport } from "./versions";

/** While a run is on, the page looks this often whether it has locked. */
const EVERY = 4000;
/** Browsers count no further than this, which is 24.8 days. */
const LONGEST_TIMER = 2 ** 31 - 1;

/**
 * Turns true at the moment itself, so that nobody has to load the page again. Timers stand
 * still while a computer sleeps, so the clock is read again on each visit and each new answer.
 */
function useHasPassed(moment: string | undefined, visits: string, answer: unknown): boolean {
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

/** Everything about one report: what was forecast, what happened, and what comes next. */
export function useReport(id: number, wanted: string | null) {
  const visits = String(useVisits());
  const load = useCallback(() => loadReport(id), [id]);
  const report = useAnswer(load, visits);
  const sources = useAnswer(listSources, visits);
  const { data, reload } = report;

  const running = data?.runs.find((run) => run.status === "running") ?? null;
  useEffect(() => (data && running ? afterPause(EVERY, reload) : undefined), [data, running, reload]);

  const versions = data?.versions ?? [];
  const version = choose(versions, wanted);

  // The price of the outside market can come some seconds after the lock.
  const asked = version?.counting.eps_beat;
  const waits = asked?.forecast.market?.status === "fetching";
  const { run: newer, gaveUp } = useRun(waits ? asked.run.id : null);
  const market =
    newer?.forecasts.find((forecast) => forecast.market)?.market ?? asked?.forecast.market ?? null;

  const judged = (question: Question): Judged => ({
    forecast: version?.counting[question]?.forecast ?? null,
    result: newest(data?.results ?? [], question),
    elsewhere: versions.some((other) => other.counting[question]),
  });

  const passed = useHasPassed(data?.event.report_at, visits, data);
  return {
    ...report,
    sources: sources.data,
    out: passed || (data?.event.state.startsWith("result_") ?? false),
    running,
    version,
    eps: judged("eps_beat"),
    index: judged("beats_index"),
    market,
    gaveUp,
  };
}
