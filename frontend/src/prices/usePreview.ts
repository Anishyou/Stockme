import { useEffect, useMemo, useState } from "react";
import { preview, previewPath } from "../api/prices";
import type { Company, PriceWish } from "../api/types";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";

/** Typing, and the arrow keys on the cards, change the wish many times in a row. */
const PAUSE = 500;

/** What the question would say if it were asked now, or why it cannot be. Nothing is stored. */
export function usePreview(company: Company | null, wish: PriceWish | null) {
  const path = company && wish ? previewPath(company.id, wish) : null;
  const [asked, setAsked] = useState(path);
  useEffect(() => {
    const timer = setTimeout(() => {
      setAsked(path);
    }, PAUSE);
    return () => {
      clearTimeout(timer);
    };
  }, [path]);
  const load = useMemo(() => (asked === null ? null : () => preview(asked)), [asked]);
  const answer = useAnswer(load, String(useVisits()));
  // The answer to the wish before is none to this one.
  return path === asked ? answer : { ...answer, data: null, error: null };
}
