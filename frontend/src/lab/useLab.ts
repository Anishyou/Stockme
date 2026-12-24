import { useCallback, useEffect, useState } from "react";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { readPlace, writePlace, type Place } from "./address";
import { loadLab, pairFinder, type Lab } from "./loadLab";

/** What the owner chose, and the last complete answer to it. */
export function useLab() {
  const [place, setPlace] = useState(readPlace);
  // The address can change without a new page, such as by the Back button.
  useEffect(() => {
    const onBack = () => {
      setPlace(readPlace());
    };
    window.addEventListener("popstate", onBack);
    return () => {
      window.removeEventListener("popstate", onBack);
    };
  }, []);
  // Another choice of models changes the leaderboard only, which asks for itself.
  const { question, horizon, level, first, second } = place;
  const [find] = useState(pairFinder);
  const ask = useCallback(
    () => loadLab({ question, horizon, level, first, second }, find),
    [question, horizon, level, first, second, find],
  );
  // Results are recorded elsewhere, so whoever comes back gets the numbers of now.
  const visit = useVisits();
  const { data, error, reload } = useAnswer(ask, String(visit));

  // Until the answer to a new choice is there, the page still has the one before.
  const [kept, setKept] = useState<Lab | null>(null);
  if (data !== null && data !== kept) setKept(data);

  const choose = useCallback((change: Partial<Place>) => {
    setPlace((before) => {
      const next = { ...before, ...change };
      writePlace(next);
      return next;
    });
  }, []);
  return {
    place,
    choose,
    // After a failure the numbers of another choice would pass for the ones asked for.
    lab: data ?? (error ? null : kept),
    waiting: data === null,
    error,
    reload,
  };
}
