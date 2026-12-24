import { useCallback, useEffect } from "react";
import { listPriceResults, showPriceQuestion } from "../api/prices";
import { listAllRuns, listSources } from "../api/reports";
import type { EventRun, PriceQuestion, PriceResult } from "../api/types";
import { afterPause, useVisits } from "../lib/browser";
import { part, type Part } from "../lib/part";
import { useAnswer } from "../lib/useAnswer";
import { useHasPassed } from "../lib/useHasPassed";
import { useMarketPrice } from "../reports/useMarketPrice";
import { choose, loadVersions, type Version } from "../reports/versions";
import { stateNow } from "./words";

/** While a run is on, the page looks this often whether it has locked. */
const EVERY = 4000;
/** While the close is missing. The service itself looks for it every hour. */
const EVERY_MINUTE = 60_000;

interface Loaded {
  question: PriceQuestion;
  /** The runs, newest first, and what came of them in the order in which they locked */
  work: Part<{ runs: EventRun[]; versions: Version[] }>;
  /** Newest first, corrected ones as well */
  results: Part<PriceResult[]>;
}

async function loadWork(id: number) {
  const runs = await listAllRuns("price", id);
  return { runs, versions: await loadVersions(runs) };
}

/** Without the question there is no page. All other parts can fail by themselves. */
async function loadPrice(id: number): Promise<Loaded> {
  const [question, work, results] = await Promise.all([
    showPriceQuestion(id),
    part(loadWork(id)),
    part(listPriceResults(id)),
  ]);
  return { question, work, results };
}

/** Everything about one price question: what was forecast, what happened, and what comes next. */
export function usePrice(id: number, wanted: string | null) {
  const visits = String(useVisits());
  const load = useCallback(() => loadPrice(id), [id]);
  const answer = useAnswer(load, visits);
  const sources = useAnswer(listSources, visits);
  const { data, reload } = answer;
  const question = data?.question;
  const late = useHasPassed(question?.lock_before, visits, data);
  const over = useHasPassed(question?.closes_at, visits, data);
  const state = question ? stateNow(question.state, late, over) : null;

  const running = data?.work.data?.runs.find((run) => run.status === "running") ?? null;
  const pause = running ? EVERY : state === "result_missing" ? EVERY_MINUTE : null;
  useEffect(
    () => (data && pause !== null ? afterPause(pause, reload) : undefined),
    [data, pause, reload],
  );

  const version = choose(data?.work.data?.versions ?? [], wanted);
  const counting = version?.counting.closes_above;
  return {
    ...answer,
    ...useMarketPrice(counting),
    sources: sources.data,
    late,
    over,
    state,
    running,
    version,
    forecast: counting?.forecast ?? null,
    result: data?.results.data?.[0] ?? null,
  };
}
