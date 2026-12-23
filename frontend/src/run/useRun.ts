import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/request";
import { showRun } from "../api/runs";
import type { Run } from "../api/types";

const EVERY = 1000;
const LONGEST_PAUSE = 15_000;

interface Seen {
  id: number;
  run: Run | null;
  /** It was still running when this page first saw it */
  live: boolean;
  /** The last look got no answer. It keeps trying. */
  offline: boolean;
  missing: boolean;
}

/**
 * Follows a run until it ends. It pauses while the page is hidden, and after a lost
 * connection it tries again, less and less often.
 */
export function useRun(id: number | null) {
  const [seen, setSeen] = useState<Seen | null>(null);

  /** Takes in a newer picture of the run. One that has ended does not open again. */
  const take = useCallback((run: Run) => {
    setSeen((before) =>
      before?.id === run.id && before.run && before.run.status !== "running"
        ? before
        : {
            id: run.id,
            run,
            live: run.status === "running" || (before?.id === run.id && before.live),
            offline: false,
            missing: false,
          },
    );
  }, []);

  useEffect(() => {
    if (id === null) return;
    const stop = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let looking = false;
    let over = false;

    async function look(runId: number) {
      if (looking || over || document.hidden) return;
      clearTimeout(timer);
      looking = true;
      try {
        const run = await showRun(runId, stop.signal);
        failures = 0;
        over = run.status !== "running";
        if (!stop.signal.aborted) take(run);
      } catch (error) {
        failures += 1;
        const missing = error instanceof ApiError && error.status === 404;
        over = missing;
        if (!stop.signal.aborted) {
          setSeen((before) => ({
            id: runId,
            run: before?.id === runId ? before.run : null,
            live: before?.id === runId && before.live,
            offline: !missing,
            missing,
          }));
        }
      }
      looking = false;
      if (!over && !stop.signal.aborted) {
        const pause = failures > 0 ? Math.min(EVERY * 2 ** failures, LONGEST_PAUSE) : EVERY;
        timer = setTimeout(() => void look(runId), pause);
      }
    }

    const again = () => {
      failures = 0;
      void look(id);
    };
    document.addEventListener("visibilitychange", again);
    window.addEventListener("online", again);
    void look(id);
    return () => {
      stop.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", again);
      window.removeEventListener("online", again);
    };
  }, [id, take]);

  const current = seen?.id === id ? seen : null;
  return {
    run: current?.run ?? null,
    live: current?.live ?? false,
    offline: current?.offline ?? false,
    missing: current?.missing ?? false,
    take,
  };
}
