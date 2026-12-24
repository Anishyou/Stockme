import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/request";
import { afterPause } from "./browser";

const FIRST_PAUSE = 2000;
const LONGEST_PAUSE = 30_000;

interface State<T> {
  ask: (() => Promise<T>) | null;
  data: T | null;
  error: ApiError | null;
}

/**
 * Loads something and keeps the last answer while it loads again. Give it a function that
 * stays the same between renders, or null for nothing to load. It loads again whenever
 * the version changes, and tries again by itself while the service is away.
 */
export function useAnswer<T>(ask: (() => Promise<T>) | null, version = "") {
  const [state, setState] = useState<State<T>>({ ask, data: null, error: null });
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (!ask) return;
    let current = true;
    let failures = 0;
    let stop: (() => void) | undefined;

    async function load(from: () => Promise<T>) {
      try {
        const data = await from();
        if (current) setState({ ask: from, data, error: null });
      } catch (problem) {
        if (!current) return;
        const error = problem as ApiError;
        setState((before) => ({
          ask: from,
          data: before.ask === from ? before.data : null,
          error,
        }));
        if (!(error instanceof ApiError) || !error.lost) return;
        stop = afterPause(
          Math.min(FIRST_PAUSE * 2 ** failures, LONGEST_PAUSE),
          () => void load(from),
        );
        failures += 1;
      }
    }

    void load(ask);
    return () => {
      current = false;
      stop?.();
    };
  }, [ask, version, round]);

  const reload = useCallback(() => {
    setRound((n) => n + 1);
  }, []);
  // An answer to another question, such as the runs of the event before, is no answer.
  const { data, error } = state.ask === ask ? state : { data: null, error: null };
  return { data, error, reload };
}
