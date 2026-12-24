import { useCallback, useEffect } from "react";
import { showWhoSaysWhat } from "../api/reports";
import type { SubjectKind, WhoSaysWhat } from "../api/types";
import { afterPause } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";

const EVERY = 4000;

/** Polymarket's price can come some seconds after the lock, and one model can still be at work. */
const isComing = ({ polymarket, one_model }: WhoSaysWhat) =>
  polymarket.market?.status === "fetching" || one_model.status === "running";

/**
 * Who said what. The service chooses the forecasts, so this never depends on the team that the
 * page shows. It asks again with all news of the page, and while an answer is on its way.
 */
export function useVoices(kind: SubjectKind, id: number, news: string) {
  const load = useCallback(() => showWhoSaysWhat(kind, id), [kind, id]);
  const voices = useAnswer(load, news);
  const { data, reload } = voices;
  useEffect(() => (data?.some(isComing) ? afterPause(EVERY, reload) : undefined), [data, reload]);
  return voices;
}
