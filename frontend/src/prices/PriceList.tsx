import { useEffect } from "react";
import { listPriceQuestions } from "../api/prices";
import { listSources } from "../api/reports";
import type { Call, PriceQuestion, PriceState } from "../api/types";
import { useVisits } from "../lib/browser";
import { showDay, showMoment } from "../lib/dates";
import { chanceText, perShare } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { Kinds } from "../reports/Kinds";
import css from "../reports/ReportList.module.css";
import { Rows } from "../reports/Rows";
import { SIDES, levelOf, sideOf } from "../run/question";
import { ButtonLink } from "../ui/ButtonLink";
import { State, type Tone } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { LIST, questionLink } from "./address";
import { COMES, arrivalOf } from "./arrival";
import { HORIZONS, closeOf, standing, verdict } from "./words";

const OPEN: PriceState[] = ["no_forecast", "running", "locked"];

const TONES: Partial<Record<PriceState, Tone>> = { running: "on", locked: "on", result_missing: "warn" };
const CALLS: Partial<Record<Call, Tone>> = { right: "good", wrong: "bad" };

/** The next day first, then the ones that are over, the last one first. */
async function loadList() {
  const all = await listPriceQuestions();
  const isOpen = ({ state }: PriceQuestion) => OPEN.includes(state);
  return { open: all.filter(isOpen), past: all.filter((q) => !isOpen(q)).reverse() };
}

export function PriceList() {
  const { data, error, reload } = useAnswer(loadList, String(useVisits()));
  useEffect(() => {
    document.title = "Share price forecasts · Stockme";
  }, []);
  const empty = data && data.open.length + data.past.length === 0;
  const sources = useAnswer(empty ? listSources : null).data;
  return (
    <main className={css.page}>
      <div className={css.top}>
        <div>
          <Kinds current={LIST} />
          <h1>Share price forecasts</h1>
          <p>Will a share go up? Ask, let the agents forecast, wait, and see how close it was.</p>
        </div>
        {!empty && <ButtonLink href="/">Ask a question</ButtonLink>}
      </div>
      {error && <Trouble error={error} old={data !== null} onRetry={reload} />}
      {!data && !error && <p className={css.quiet}>Loading the questions.</p>}
      {empty && (
        <section aria-label="First steps" className={css.beginning}>
          <h2>No question yet</h2>
          <p>
            Choose a company and how far ahead. The agents answer before a deadline, their forecast is
            locked, and Polymarket’s price is saved beside it if it asks the same. After the day, the
            closing price {COMES[arrivalOf(sources)]}.
          </p>
          <div>
            <ButtonLink href="/">Ask a question</ButtonLink>
          </div>
        </section>
      )}
      {data && !empty && (
        <>
          <Rows title="Open" items={data.open} row={(one) => <Row question={one} />}>
            No question is open.
          </Rows>
          {data.past.length > 0 && <Rows title="Past" items={data.past} row={(one) => <Row question={one} />} />}
        </>
      )}
    </main>
  );
}

function Row({ question }: { question: PriceQuestion }) {
  const { company, state, level_kind, last_close, currency, forecast, result } = question;
  const tone = result ? CALLS[forecast?.call ?? "no_call"] : TONES[state];
  const word = result ? verdict(question) : standing(state, question);
  return (
    <a className={css.row} href={questionLink(question.id)}>
      <span className={css.name}>
        {company.name}
        <span>
          {company.ticker}, {HORIZONS[question.horizon].toLowerCase()}
        </span>
      </span>
      <span className={css.facts}>
        <span>
          Above {levelOf(question)}{" "}
          <span className={css.small}>
            {level_kind === "last_close"
              ? "the last close"
              : `last close ${perShare(last_close, currency)}`}
          </span>
        </span>
        <span>{showDay(question.day)}</span>
      </span>
      <span className={css.chance}>
        {forecast && (
          <>
            {result ? `We said ${chanceText(forecast.median)}` : `${chanceText(forecast.median)} chance`}
            {forecast.made_up && (
              <>
                {" "}
                <TestMark />
              </>
            )}
            {!result && <span className={css.small}>{SIDES[sideOf(forecast.median)]}</span>}
            {forecast.versions > 1 && (
              <span className={css.small}>The first of {forecast.versions} versions</span>
            )}
          </>
        )}
      </span>
      <span className={css.state}>
        {tone ? <State tone={tone}>{word}</State> : word}
        {result && <span className={css.small}>Closed at {closeOf(result)}</span>}
        {(state === "no_forecast" || state === "running") && (
          <span className={css.small}>Lock before {showMoment(question.lock_before)}</span>
        )}
      </span>
    </a>
  );
}
