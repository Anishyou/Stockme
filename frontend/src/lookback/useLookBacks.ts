import { useCallback, useEffect } from "react";
import { listLookBacks } from "../api/lookingBack";
import { afterPause, useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";

const EVERY = 3000;

/** Everything about the forecasts of one report or price question. While one is at work, it asks
 * again and again. */
export function useLookBacks(subject: number, news: string) {
  const load = useCallback(() => listLookBacks(subject), [subject]);
  const answer = useAnswer(load, `${news} ${useVisits()}`);
  const { data, reload } = answer;
  const isOn = data?.some((one) => one.running !== null) ?? false;
  useEffect(() => (isOn ? afterPause(EVERY, reload) : undefined), [data, isOn, reload]);
  return answer;
}
