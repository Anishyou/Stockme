import { listSources } from "../api/reports";
import type { Company, Source } from "../api/types";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { CollectNow, sourcesFor } from "../reports/Collect";
import css from "./GetData.module.css";

/** Whether closing prices can arrive at all */
export const hasPrices = (sources: Source[]) =>
  sources.some((source) => source.name === "eodhd-prices" && source.usable);

/** How to switch on the source of the closing prices */
export function SwitchOn() {
  return (
    <div className={css.steps}>
      <p>Closing prices and news come from EODHD, which is switched off. To switch it on:</p>
      <ol>
        <li>Get a free key at eodhd.com.</li>
        <li>
          Write it into the file <code>.env</code> in the folder of this project, as{" "}
          <code>EODHD_API_KEY</code>. The key belongs nowhere else.
        </li>
        <li>
          Start the app again with <code>docker compose up -d</code>.
        </li>
      </ol>
    </div>
  );
}

/** Fetches what is missing about a company now, or says how to switch the source on. */
export function GetData({
  company,
  missing,
  onDone,
}: {
  company: Company;
  missing: "prices" | "news";
  onDone: () => void;
}) {
  const { data: sources, error } = useAnswer(listSources, String(useVisits()));
  if (error) return <p>Whether it can be fetched is not known. {error.message}</p>;
  if (!sources) return null;
  const isOn =
    missing === "prices"
      ? hasPrices(sources)
      : sourcesFor(sources, company.country).usable.some((source) => source.name !== "eodhd-prices");
  return isOn ? <CollectNow company={company} onDone={onDone} /> : <SwitchOn />;
}
