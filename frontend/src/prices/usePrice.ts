import { useCallback, useEffect } from "react";
import { listPriceResults, showPriceQuestion } from "../api/prices";
import { listAllRuns, listSources } from "../api/reports";
import { afterPause, useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { useHasPassed } from "../lib/useHasPassed";
import { useMarketPrice } from "../reports/useMarketPrice";
import { choose, loadVersions } from "../reports/versions";
import { stateNow } from "./words";

/** While a run is on, the page looks this often whether it has locked. */
const EVERY = 4000;
/** While the close is missing. The service itself looks for it every hour. */
const EVERY_MINUTE = 60_000;

async function loadWork(id: number) {
  const runs = await listAllRuns("price", id);
  return { runs, versions: await loadVersions(runs) };
}

/** One part of the page */
function usePart<T>(ask: (id: number) => Promise<T>, id: number, visits: string) {
  const load = useCallback(() => ask(id), [ask, id]);
  return useAnswer(load, visits);
}

/** Looks at a part again after each pause. */
function useAgain({ data, reload }: { data: unknown; reload: () => void }, pause: number | null) {
  useEffect(
    () => (data !== null && pause !== null ? afterPause(pause, reload) : undefined),
    [data, pause, reload],
  );
}

/**
 * Everything about one price question: what was forecast, what happened, and what comes next.
 * The question, its runs and its results come by themselves, so that one that fails or never
 * answers does not take the others along. Without the question there is no page.
 */
export function usePrice(id: number, wanted: string | null) {
  const visits = String(useVisits());
  const asked = usePart(showPriceQuestion, id, visits);
  /** The runs, newest first, and what came of them in the order in which they locked */
  const work = usePart(loadWork, id, visits);
  /** Newest first, corrected ones as well */
  const results = usePart(listPriceResults, id, visits);
  const sources = useAnswer(listSources, visits);

  const question = asked.data;
  const late = useHasPassed(question?.lock_before, visits, question);
  const over = useHasPassed(question?.closes_at, visits, question);
  const result = results.data?.[0] ?? null;
  // Each part can be newer than the others, and a result settles it.
  const state = question && (result ? "result_recorded" : stateNow(question.state, late, over));
  const running = work.data?.runs.find((run) => run.status === "running") ?? null;

  const isOn = running !== null || question?.state === "running";
  const isMissing = state === "result_missing" || (state === "result_recorded" && !result);
  useAgain(asked, isOn ? EVERY : isMissing ? EVERY_MINUTE : null);
  useAgain(work, isOn ? EVERY : null);
  useAgain(results, isMissing ? EVERY_MINUTE : null);

  const { reload: askAgain } = asked;
  const { reload: workAgain } = work;
  const { reload: resultsAgain } = results;
  const reload = useCallback(() => {
    askAgain();
    workAgain();
    resultsAgain();
  }, [askAgain, workAgain, resultsAgain]);

  const version = choose(work.data?.versions ?? [], wanted);
  const counting = version?.counting.closes_above;
  return {
    question,
    error: asked.error,
    work,
    results,
    reload,
    ...useMarketPrice(counting),
    sources: sources.data,
    late,
    over,
    state,
    running,
    version,
    forecast: counting?.forecast ?? null,
    result,
  };
}
