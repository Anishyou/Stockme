import { useRef, useState } from "react";
import { collect } from "../api/reports";
import { ApiError } from "../api/request";
import type { Collected, Company, Country, Source } from "../api/types";
import { capital, list, sentence } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./Band.module.css";
import { inWords } from "./useSave";

/** Others are shown under the name that the API gives them. */
const NAMES: Record<string, string> = {
  "finnhub-earnings": "earnings dates from Finnhub",
  "finnhub-news": "news from Finnhub",
  "eodhd-news": "news from EODHD",
  "eodhd-prices": "closing prices from EODHD (never shown to agents)",
  edgar: "filings from SEC EDGAR",
};
export const nameOf = (source: string) => NAMES[source] ?? source;
const FROM: Record<Country, string> = { US: "the United States", DE: "Germany" };

/** What can be collected about a company, or why nothing can. */
export function sourcesFor(sources: Source[], country: Country): { usable: Source[]; why: string | null } {
  const on = sources.filter((source) => source.usable);
  const usable = on.filter((source) => source.countries.includes(country));
  if (usable.length > 0) return { usable, why: null };
  if (on.length > 0) {
    return { usable, why: `No source that is switched on covers companies from ${FROM[country]}.` };
  }
  // One setting can switch on several sources, so each hint is given once.
  const hints = [...new Set(sources.map((source) => source.problem))].map((problem) => {
    const names = sources.filter((s) => s.problem === problem).map((s) => nameOf(s.name));
    return problem === null ? "" : ` ${capital(list(names))}: ${sentence(problem)}`;
  });
  return { usable, why: `No source is switched on.${hints.join("")}` };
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
  onDone: () => void;
}

export function Collect({ company, sources, byHand, onDone }: Props) {
  if (!sources) return null;
  const { usable, why } = sourcesFor(sources, company.country);
  return (
    <section aria-label="Documents" className={css.block}>
      <h2>Documents</h2>
      <p className={css.lead}>
        {why ??
          `The agents read what is stored about ${company.name}. Switched on: ${list(usable.map((s) => nameOf(s.name)))}.`}
        {why && byHand && " You can still add documents by hand when you prepare a run."}
        {!why && usable.some((source) => source.daily) && " It is also collected once a day by itself."}
      </p>
      {!why && <CollectNow company={company} onDone={onDone} />}
    </section>
  );
}
