import { useEffect, useRef, useState } from "react";
import { messageOf, type ApiError } from "../api/request";
import type { PriceQuestion, PriceState } from "../api/types";
import { showDay, showMoment, showWeekday } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { capital, sentence } from "../lib/words";
import { Arguments } from "../reports/Arguments";
import band from "../reports/Band.module.css";
import { Collect } from "../reports/Collect";
import { Answer } from "../reports/Forecast";
import css from "../reports/ReportPage.module.css";
import { Runs } from "../reports/Runs";
import { Versions } from "../reports/Versions";
import { runLink } from "../run/address";
import { levelOf, likely } from "../run/question";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { LIST, askLink, writeVersion } from "./address";
import { GetData } from "./GetData";
import { LookAgain } from "./LookAgain";
import { ModelAnswers } from "./ModelAnswers";
import { PriceOutcome } from "./PriceOutcome";
import { PriceResults } from "./PriceResults";
import { TradingHours } from "./TradingHours";
import { usePrice } from "./usePrice";
import { HORIZONS, about, ask, expectation, outcome, standing } from "./words";

/** One question about a share price: the forecast before its day, and how close it was after it. */
export function PricePage({
  id,
  version: first,
  isNew,
}: {
  id: number;
  version: string | null;
  /** It was asked a moment ago, on the same page. */
  isNew: boolean;
}) {
  const [wanted, setWanted] = useState(first);
  const [looking, setLooking] = useState(false);
  const page = usePrice(id, wanted);
  const { question, error, state, work, results, late, over, version, forecast, result, market } = page;
  const name = question ? `${question.company.name}, ${showDay(question.day)}` : "Share price";
  useEffect(() => {
    document.title = `${name} · Stockme`;
  }, [name]);

  // The form that asked the question is gone, and the place of the keyboard with it.
  const headline = useRef<HTMLHeadingElement>(null);
  const arrived = question !== null;
  useEffect(() => {
    if (arrived && isNew) headline.current?.focus();
  }, [arrived, isNew]);

  if (!question || !state) {
    const missing = error?.status === 404;
    return (
      <main className={css.alone}>
        <h1>
          {missing
            ? "There is no such question"
            : error
              ? "The question cannot be shown"
              : "Loading the question"}
        </h1>
        {error && !missing && <p role="alert">{sentence(error.message)}</p>}
        {error && <a href={LIST}>All price questions</a>}
      </main>
    );
  }

  // What is on the page already stays there, but it can be out of date.
  const old = error ?? (work.data && work.error) ?? (results.data && results.error);
  const title =
    forecast && result
      ? outcome(question, forecast, result)
      : forecast
        ? expectation(question, forecast)
        : ask(question);
  return (
    <main className={css.page}>
      {old && (
        <p role="status" className={css.offline}>
          {sentence(messageOf(old))} What stands here may be out of date.
        </p>
      )}
      <section aria-label="Forecast" className={css.top}>
        <div className={css.words}>
          <p className={css.where}>
            <a href={LIST}>All price questions</a>
            <span>{name}</span>
          </p>
          <h1 ref={headline} tabIndex={-1}>
            {title}
          </h1>
          <p className={css.lead}>
            {forecast && `${ask(question)} `}
            {about(question, late)}
          </p>
          {version?.fake && (
            <div className={css.notes}>
              <p>Fake agents made up answers here. This is a test, not a forecast.</p>
            </div>
          )}
          {work.data && work.data.versions.length > 1 && version && (
            <Versions
              of="question"
              versions={work.data.versions}
              shown={version}
              onChoose={(next) => {
                setWanted(next);
                writeVersion(id, next);
              }}
            />
          )}
          {work.data ? (
            <NextStep
              question={question}
              state={state}
              late={late}
              running={page.running?.id ?? null}
              onNews={page.reload}
            />
          ) : (
            <Missing what="The runs and forecasts" error={work.error} onRetry={work.reload} />
          )}
          {version && forecast && <ModelAnswers key={version.key} run={version.run} forecast={forecast} />}
        </div>
        {forecast && (
          <div className={css.answer}>
            <Answer
              key={version?.key}
              forecast={forecast}
              likely={likely("closes_above", "", question)}
              market={market}
              gaveUp={page.gaveUp}
            />
            {market && NOT_ASKED[market.status] && (
              <p className={band.small}>{NOT_ASKED[market.status]}</p>
            )}
          </div>
        )}
      </section>
      {result && (
        <PriceOutcome
          question={question}
          result={result}
          forecast={work.data ? forecast : "unknown"}
          market={market}
        />
      )}
      {version && <Arguments key={version.run.id} run={version.run} />}
      <div className={band.band}>
        <div className={band.column}>
          {results.data ? (
            <PriceResults
              question={question}
              results={results.data}
              over={over}
              onLook={() => {
                setLooking(true);
              }}
            />
          ) : (
            <Missing what="The result" error={results.error} onRetry={results.reload} />
          )}
          {work.data && <Runs kind="price" id={id} runs={work.data.runs} out={late} />}
        </div>
        <div className={band.column}>
          <Facts question={question} />
          <Collect
            company={question.company}
            sources={page.sources}
            byHand={false}
            onDone={page.reload}
          />
        </div>
      </div>
      {looking && (
        <LookAgain
          question={question}
          hasResult={result !== null}
          onDone={page.reload}
          onClose={() => {
            setLooking(false);
          }}
        />
      )}
    </main>
  );
}

/** Why there is no price to compare, where the price itself says nothing about it */
const NOT_ASKED: Partial<Record<string, string>> = {
  not_covered: "Polymarket only asks about US shares, so there is no price of it to compare.",
  not_asked: "Polymarket was not asked for its price. It never is for tests with fake agents.",
};

/** What comes next, and by when. Nothing once the result is there. */
function NextStep({
  question,
  state,
  late,
  running,
  onNews,
}: {
  question: PriceQuestion;
  state: PriceState;
  late: boolean;
  running: number | null;
  onNews: () => void;
}) {
  const day = showDay(question.day);
  if (state === "result_recorded") return null;
  const watch = running !== null && (
    <ButtonLink href={runLink("price", question.id, running)}>Watch the run</ButtonLink>
  );
  return (
    <div className={css.next}>
      <p>
        <strong className={css.state}>{standing(state, question)}.</strong>{" "}
        {state === "locked"
          ? "Nothing can change the forecast now. The closing price of that day comes by itself."
          : state === "result_missing"
            ? "It comes by itself, usually on the next trading day and sometimes up to three days later. If the exchange did not trade that day, there will never be a result."
            : state === "too_late"
              ? `None locked before the deadline. The closing price of ${day} is recorded all the same.`
              : state === "running"
                ? "The number stays hidden until the lock."
                : "A run has to lock one before the deadline."}
      </p>
      {running !== null && state === "locked" && <p>Another run is on.</p>}
      {state === "no_forecast" && (
        <>
          <TradingHours country={question.company.country} />
          <ButtonLink href={runLink("price", question.id)}>Prepare a run</ButtonLink>
        </>
      )}
      {!late && watch}
      {state === "too_late" && (
        <ButtonLink look="outline" href={askLink(question.company.id)}>
          Ask a new question
        </ButtonLink>
      )}
      {state === "result_missing" && (
        <GetData company={question.company} missing="prices" onDone={onNews} />
      )}
    </div>
  );
}

/** One part that is not there, or not yet, while the rest of the page is */
const Missing = ({
  what,
  error,
  onRetry,
}: {
  /** "The result" */
  what: string;
  error: ApiError | null;
  onRetry: () => void;
}) =>
  error ? (
    <div role="alert" className={css.next}>
      <p>
        {what} could not be loaded. {sentence(messageOf(error))}
      </p>
      <Button onClick={onRetry}>Try again</Button>
    </div>
  ) : (
    <p role="status">Loading {what.toLowerCase()}.</p>
  );

/** What was asked, word for word. None of it can change. */
function Facts({ question }: { question: PriceQuestion }) {
  const { company, currency } = question;
  const facts: [name: string, value: string, about: string][] = [
    ["Company", company.name, company.ticker],
    ["Day", showWeekday(question.day), `${capital(HORIZONS[question.horizon].toLowerCase())} ahead`],
    [
      "Price to beat",
      levelOf(question),
      question.level_kind === "last_close" ? "The last close" : "Chosen when it was asked",
    ],
    ["Last close", perShare(question.last_close, currency), `On ${showDay(question.last_close_day)}`],
    ["Lock before", showMoment(question.lock_before), "Later, a forecast would already know too much"],
  ];
  return (
    <section aria-label="The question" className={band.block}>
      <h2>The question</h2>
      <dl className={band.facts}>
        {facts.map(([name, value, about]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              {value}
              <span>{about}</span>
            </dd>
          </div>
        ))}
      </dl>
      <p className={band.lead}>
        What counts is the official closing price at home, as it is published that day. Exactly the
        price to beat is a no. Dividends are not added back. If the shares are split, the close is
        counted in the shares of the day of the last close. None of this can change any more.
      </p>
    </section>
  );
}
