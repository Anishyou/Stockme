import { useRef, useState } from "react";
import { collect } from "../api/reports";
import { ApiError } from "../api/request";
import type { Collected, Company, Country, Source } from "../api/types";
import { HowTo, topicOf, type Topic } from "../connect/HowTo";
import { hasPrices } from "../prices/arrival";
import { capital, list, sentence } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./Band.module.css";
import { inWords } from "./useSave";
import { FROM } from "./words";

/** Others are shown under the name that the API gives them. */
const NAMES: Record<string, string> = {
  "finnhub-earnings": "earnings dates from Finnhub",
  "finnhub-news": "news from Finnhub",
  "eodhd-news": "news from EODHD",
  "eodhd-prices": "closing prices from EODHD",
  edgar: "filings from SEC EDGAR",
};
export const nameOf = (source: string) => NAMES[source] ?? source;

/**
 * What can be collected about a company, or why nothing can, and which sources to connect then.
 * One that nobody described here has no steps, so it is not offered.
 */
export function sourcesFor(
  sources: Source[],
  country: Country,
): { usable: Source[]; why: string | null; topics: Topic[] } {
  const on = sources.filter((source) => source.usable);
  const usable = on.filter((source) => source.countries.includes(country));
  if (usable.length > 0) return { usable, why: null, topics: [] };
  const off = sources.filter((source) => !source.usable && source.countries.includes(country));
  const topics = [...new Set(off.flatMap((source) => topicOf(source.name) ?? []))];
  const why =
    on.length > 0
      ? `No connected source covers companies from ${FROM[country]}.`
      : "No source of news, dates or prices is connected yet.";
  return { usable, why, topics };
}

function told({ source, new: found, error }: Collected): string {
  const name = nameOf(source);
  return capital(
    error !== null ? `${name} failed: ${sentence(error)}` : `${name}: ${found || "nothing"} new.`,
  );
}

type State =
  | { at: "rest" }
  | { at: "work" }
  | { at: "done"; news: string[] }
  | { at: "failed"; problem: string };

const LOST =
  "No answer came. The collection may still be going on, so look again in some minutes before you repeat it.";

/** Asks every source about one company now. That can take minutes, so it says what it does. */
export function CollectNow({ company, onDone }: { company: Company; onDone: () => void }) {
  const [state, setState] = useState<State>({ at: "rest" });
  const on = useRef(false);

  async function start() {
    if (on.current) return;
    on.current = true;
    setState({ at: "work" });
    try {
      setState({ at: "done", news: (await collect(company.id)).map(told) });
    } catch (error) {
      const lost = error instanceof ApiError && error.lost;
      setState({ at: "failed", problem: lost ? LOST : inWords(error) });
    }
    on.current = false;
    onDone();
  }

  return (
    <>
      <div>
        <Button
          idle={state.at === "work"}
          aria-label={`Collect now for ${company.name}`}
          onClick={() => void start()}
        >
          {state.at === "work" ? "Collecting" : "Collect now"}
        </Button>
      </div>
      <div role="status">
        {state.at === "work" && <p className={css.lead}>This can take some minutes.</p>}
        {state.at === "failed" && <p>{state.problem}</p>}
        {state.at === "done" && state.news.map((line) => <p key={line}>{line}</p>)}
      </div>
    </>
  );
}

interface Props {
  company: Company;
  /** Null while they are not known */
  sources: Source[] | null;
  /** Documents can still be added by hand */
  byHand: boolean;
  /** Without closing prices there will be no result. */
  needsPrices?: boolean;
  onDone: () => void;
}

export function Collect({ company, sources, byHand, needsPrices = false, onDone }: Props) {
  if (!sources) return null;
  const { usable, why, topics: asked } = sourcesFor(sources, company.country);
  const noPrices = needsPrices && !hasPrices(sources);
  const topics = noPrices ? [...new Set<Topic>(["eodhd", ...asked])] : asked;
  return (
    <section aria-label="Documents" className={css.block}>
      <h2>Documents</h2>
      <p className={css.lead}>
        {why ??
          `The agents read what is stored about ${company.name}. Connected: ${list(usable.map((s) => nameOf(s.name)))}.`}
        {why && byHand && " You can still add documents by hand when you prepare a run."}
        {!why && usable.some((source) => source.daily) && " It is also collected once a day by itself."}
        {!why && noPrices && " A price service is not among them."}
      </p>
      {topics.length > 0 && <HowTo topics={topics} />}
      {!why && <CollectNow company={company} onDone={onDone} />}
    </section>
  );
}
