import { listSources } from "../api/reports";
import type { Company } from "../api/types";
import { HowTo } from "../connect/HowTo";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { CollectNow, sourcesFor } from "../reports/Collect";
import { Trouble } from "../ui/Trouble";
import { hasPrices } from "./arrival";
import css from "./GetData.module.css";

/** That the source of the closing prices is off, and the way to change that */
export function NotConnected() {
  return (
    <div className={css.off}>
      <p>Closing prices are not connected yet, so none can come in.</p>
      <HowTo topics={["eodhd"]} />
    </div>
  );
}

/** Fetches what is missing about a company now, or says that its source is not connected. */
export function GetData({
  company,
  missing,
  onDone,
}: {
  company: Company;
  missing: "prices" | "news" | "dates";
  onDone: () => void;
}) {
  const { data: sources, error, reload } = useAnswer(listSources, String(useVisits()));
  if (error) return <Trouble what="What can be fetched" error={error} onRetry={reload} />;
  if (!sources) return null;
  if (missing === "prices") {
    return hasPrices(sources) ? <CollectNow company={company} onDone={onDone} /> : <NotConnected />;
  }
  const { usable, topics } = sourcesFor(sources, company.country);
  if (missing === "dates") {
    return usable.some((source) => source.name === "finnhub-earnings") ? (
      <CollectNow company={company} onDone={onDone} />
    ) : null;
  }
  if (usable.some((source) => source.name !== "eodhd-prices")) {
    return <CollectNow company={company} onDone={onDone} />;
  }
  return (
    <div className={css.off}>
      <p>No source of news is connected for this company.</p>
      {topics.length > 0 && <HowTo topics={topics} />}
    </div>
  );
}
