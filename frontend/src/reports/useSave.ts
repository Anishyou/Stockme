import { useRef, useState } from "react";
import { ApiError, messageOf } from "../api/request";
import { sentence } from "../lib/words";

const FIELDS: Record<string, string> = {
  name: "Name",
  ticker: "Ticker",
  isin: "ISIN",
  period: "Period",
  report_at: "Report time",
  refused_source_time: "Time of the source",
  eps_estimate: "Estimate",
  eps_basis: "Basis",
  currency: "Currency",
  reported_eps: "Reported earnings per share",
  share_change_pct: "Change of the share",
  index_change_pct: "Change of the index",
  source_url: "Source address",
  reason: "Reason",
};

/** The API names its own fields and calls a report an event. Here they are named as on the page. */
export function inWords(error: unknown): string {
  const text = messageOf(error)
    .replace(/(^|\. )([a-z_]+): /g, (all, start: string, field: string) =>
      FIELDS[field] ? `${start}${FIELDS[field]}: ` : all,
    )
    .replace(/String should match pattern '.*?'(?=\. |$)/g, "this is not written as it should be")
    .replace(/\ban event\b/g, "a report")
    .replace(/\b(this|the|no) event\b/gi, "$1 report");
  return sentence(text);
}

/** Saves one thing at a time, however often somebody presses. */
export function useSave() {
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const on = useRef(false);

  async function save(act: () => Promise<void>) {
    if (on.current) return;
    on.current = true;
    setSaving(true);
    setProblem(null);
    try {
      await act();
    } catch (error) {
      setProblem(
        error instanceof ApiError && error.lost
          ? `${inWords(error)} It may be saved all the same. You can save again: nothing is stored twice.`
          : inWords(error),
      );
    }
    on.current = false;
    setSaving(false);
  }

  /** What was wrong is being put right, so it need not stand there any longer. */
  const forget = () => {
    setProblem(null);
  };
  return { saving, problem, setProblem, forget, save };
}
