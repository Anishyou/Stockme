import { useCallback, useEffect, useState } from "react";
import type { ApiError } from "../api/request";

/**
 * Loads something and keeps the last answer while it loads again. Give it a function that
 * stays the same between renders, or null for nothing to load. It loads again whenever
 * the version changes.
 */
export function useAnswer<T>(ask: (() => Promise<T>) | null, version = "") {
  const [state, setState] = useState<{ data: T | null; error: ApiError | null }>({
    data: null,
    error: null,
  });
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (!ask) return;
    let current = true;
    ask().then(
      (data) => {
        if (current) setState({ data, error: null });
      },
      (error: unknown) => {
        if (current) setState((before) => ({ ...before, error: error as ApiError }));
      },
    );
    return () => {
      current = false;
    };
  }, [ask, version, round]);

  const reload = useCallback(() => {
    setRound((n) => n + 1);
  }, []);
  return { ...state, reload };
}
