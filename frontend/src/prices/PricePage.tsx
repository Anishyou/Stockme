import { useEffect, useRef, useState } from "react";
import type { ApiError } from "../api/request";
import type { PriceQuestion, PriceState } from "../api/types";
import { showDay } from "../lib/dates";
import { ONLY_PRICES, readOnlyPrices } from "../lib/pastPrices";
import { LookingBack } from "../lookback/LookingBack";
import { Arguments } from "../reports/Arguments";
import band from "../reports/Band.module.css";
import { Collect } from "../reports/Collect";
import { Answer } from "../reports/Forecast";
import css from "../reports/ReportPage.module.css";
import { Runs } from "../reports/Runs";
import { Versions } from "../reports/Versions";
import { nameOf } from "../reports/versions";
import { WhatChanged } from "../reports/WhatChanged";
import { WhoSaysWhat } from "../reports/WhoSaysWhat";
import { runLink, shareLink } from "../run/address";
import { callOf, chanceOf, levelOf } from "../run/question";
import { ButtonLink } from "../ui/ButtonLink";
import { MadeFrom } from "../teams/MadeFrom";
import { OtherTeam } from "../teams/OtherTeam";
import { TestBand, testText } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { LIST, writeVersion } from "./address";
import { COMES, arrivalOf, type Arrival } from "./arrival";
import { GetData } from "./GetData";
import { LookAgain } from "./LookAgain";
import { ModelAnswers } from "./ModelAnswers";
import { PriceOutcome } from "./PriceOutcome";
import { PriceResults } from "./PriceResults";
import { TradingHours } from "./TradingHours";
import { usePrice } from "./usePrice";
import { about, ask, factsOf, outcome, standing } from "./words";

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
  const { question, error, state, work, results, late, over, version, forecast, result, voices } = page;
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
        {error && !missing && <Trouble error={error} onRetry={page.reload} />}
        {error && <a href={LIST}>All share price forecasts</a>}
      </main>
    );
  }

  // What is on the page already stays there, but it can be out of date.
  const old = error ?? (work.data && work.error) ?? (results.data && results.error);
  const who = nameOf(version, work.data?.versions ?? []);
  const title =
    forecast && result
      ? outcome(question, forecast, result, who)
      : forecast
        ? callOf(question.company.name, forecast, "", question)
        : ask(question);
  const arrival = arrivalOf(page.sources);
  return (
    <main className={css.page}>
      <TestBand text={version && testText(version.run.agents)} />
      {old && (
        <div className={css.offline}>
          <Trouble error={old} old onRetry={page.reload} />
        </div>
      )}
      <section aria-label="Forecast" className={css.top}>
        <div className={css.words}>
          <p className={css.where}>
            <a href={LIST}>All share price forecasts</a>
            <span>{name}</span>
          </p>
          <h1 ref={headline} tabIndex={-1}>
            {title}
          </h1>
          <p className={css.lead}>
            {forecast && `${ask(question)} `}
            {about(question, late)}
          </p>
          {forecast?.locked_during_trading && (
            <p className={css.next}>
              This forecast locked during trading hours, when a newer price than the last close could be
              known. It still gets its score, but the Lab does not compare it with the price alone.
            </p>
          )}
          {version && forecast && readOnlyPrices(version.run.documents) && (
            <p className={css.next}>{ONLY_PRICES}</p>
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
              arrival={arrival}
              onNews={page.reload}
            />
          ) : (
            <Missing what="The runs and forecasts" error={work.error} onRetry={work.reload} />
          )}
          {version && <MadeFrom of={version.run.made_from} team={version.run.lineup_id} />}
          {work.data && version && (
            <WhoSaysWhat kind="price" id={id} voices={voices} versions={work.data.versions} shown={version} />
          )}
        </div>
        {forecast && (
          <div className={css.answer}>
            <Answer
              key={version?.key}
              forecast={forecast}
              chanceOf={chanceOf("closes_above", "", question)}
            />
          </div>
        )}
      </section>
      {result && (
        <PriceOutcome
          question={question}
          result={result}
          forecast={work.data ? forecast : "unknown"}
        />
      )}
      {version && result && <LookingBack id={id} version={version} news={String(result.id)} />}
      {version && <Arguments key={version.run.id} run={version.run} />}
      {version && <WhatChanged key={`changes-${version.run.id}`} run={version.run} />}
      <div className={band.band}>
        <div className={band.column}>
          {version && <OtherTeam key={`other-${version.run.id}`} run={version.run.id} kind="price" subject={id} />}
          {version && forecast && <ModelAnswers key={version.key} run={version.run} forecast={forecast} />}
          {results.data ? (
            <PriceResults
              question={question}
              results={results.data}
              over={over}
              arrival={arrival}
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
            byHand={!late}
            needsPrices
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

/** What comes next, and by when. Nothing once the result is there. */
function NextStep({
  question,
  state,
  late,
  running,
  arrival,
  onNews,
}: {
  question: PriceQuestion;
  state: PriceState;
  late: boolean;
  running: number | null;
  arrival: Arrival;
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
          ? `Nothing can change the forecast now. The closing price ${arrival === "not connected" ? "" : "of that day "}${COMES[arrival]}.`
          : state === "result_missing"
            ? `${
                arrival === "itself"
                  ? "It comes by itself, usually on the next trading day and sometimes up to three days later."
                  : `It ${COMES[arrival]}.`
              } If the exchange did not trade that day, there will never be a result.`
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
        <ButtonLink look="outline" href={shareLink(question.company.id)}>
          Ask a new question
        </ButtonLink>
      )}
      {/* How to connect it stands with the documents. */}
      {state === "result_missing" && arrival !== "not connected" && (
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
    <Trouble what={what} error={error} onRetry={onRetry} />
  ) : (
    <p role="status">Loading {what.toLowerCase()}.</p>
  );

/** What was asked, word for word. None of it can change. */
function Facts({ question }: { question: PriceQuestion }) {
  const { company } = question;
  const { day, lastClose, lock } = factsOf(question);
  const facts = [
    ["Company", company.name, company.ticker],
    day,
    [
      "Price to beat",
      levelOf(question),
      question.level_kind === "last_close" ? "The last close" : "Chosen when it was asked",
    ],
    lastClose,
    lock,
  ] as const;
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
