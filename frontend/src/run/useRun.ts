import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/request";
import { showRun } from "../api/runs";
import type { Run } from "../api/types";

const EVERY = 1000;
const LONGEST_PAUSE = 15_000;
/** The service gives up on a market price after about 20 seconds. This is for when it hangs. */
const WAIT_FOR_PRICE = 60_000;

const isRunning = (run: Run | null | undefined) => run?.status === "running";
/** The price of an outside market comes a moment after the run is done. */
const isFetching = (run: Run) => run.forecasts.some((f) => f.market?.status === "fetching");

interface Seen {
  id: number;
  run: Run | null;
  /** It was still running when this page first saw it */
  live: boolean;
  /** The last look got no answer. It keeps trying. */
  offline: boolean;
  missing: boolean;
  /** Why the last look failed, unless there is no such run */
  error: ApiError | null;
  /** The market price did not come, and nobody asks for it any more */
  gaveUp: boolean;
}

/**
 * Follows a run until it ends and its market price is there. It pauses while the page is hidden, and after a lost
 * connection it tries again, less and less often.
 */
export function useRun(id: number | null) {
  const [seen, setSeen] = useState<Seen | null>(null);
  const [round, setRound] = useState(0);

  /** Takes in a newer picture of the run. One that has ended does not open again. */
  const take = useCallback((run: Run) => {
    setSeen((before) =>
      before?.id === run.id && before.run && !isRunning(before.run) && isRunning(run)
        ? before
        : {
            id: run.id,
            run,
            live: isRunning(run) || (before?.id === run.id && before.live),
            offline: false,
            missing: false,
            error: null,
            gaveUp: false,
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
    /** When this page first saw that only the market price is missing */
    let waitingSince: number | null = null;

    async function look(runId: number) {
      if (looking || over || document.hidden) return;
      clearTimeout(timer);
      looking = true;
      try {
        const run = await showRun(runId, stop.signal);
        failures = 0;
        over = !isRunning(run) && !isFetching(run);
        if (!over && !isRunning(run)) waitingSince ??= Date.now();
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
            // A run that has ended is all here. Only its market price may be missing.
            offline: !missing && (before?.id !== runId || !before.run || isRunning(before.run)),
            missing,
            error: missing ? null : (error as ApiError),
            gaveUp: false,
          }));
        }
      }
      if (!over && waitingSince !== null && Date.now() - waitingSince >= WAIT_FOR_PRICE) {
        over = true;
        if (!stop.signal.aborted) {
          setSeen((before) => before && { ...before, gaveUp: true });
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
  }, [id, take, round]);

  const current = seen?.id === id ? seen : null;
  return {
    run: current?.run ?? null,
    live: current?.live ?? false,
    offline: current?.offline ?? false,
    missing: current?.missing ?? false,
    gaveUp: current?.gaveUp ?? false,
    error: current?.error ?? null,
    /** Looks at once, without waiting for the next try */
    lookAgain: useCallback(() => {
      setRound((n) => n + 1);
    }, []),
    take,
  };
}
