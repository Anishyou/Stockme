import { useCallback, useEffect } from "react";
import { listSources } from "../api/reports";
import { afterPause, useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { useHasPassed } from "../lib/useHasPassed";
import type { Question } from "../api/types";
import type { Judged } from "./Outcome";
import { newest } from "./results";
import { useVoices } from "./useVoices";
import { choose, loadReport } from "./versions";

/** While a run is on, the page looks this often whether it has locked. */
const EVERY = 4000;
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

  const said = versions.map(({ key, counting }) => [
    key,
    ...Object.values(counting).map(({ run, forecast }) => [run.id, forecast.scoring?.answer]),
  ]);
  // Whatever is new on the page can change what was said, or who was closest.
  const voices = useVoices("earnings", id, JSON.stringify([visits, said, data?.results.map((r) => r.id)]));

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
    voices,
  };
}
