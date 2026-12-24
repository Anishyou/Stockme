import { useEffect, useState } from "react";
import { listPriceQuestions } from "../api/prices";
import type { PriceQuestion, PriceState } from "../api/types";
import { useVisits } from "../lib/browser";
import { showDay, showMoment } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { Kinds } from "../reports/Kinds";
import css from "../reports/ReportList.module.css";
import { levelOf } from "../run/question";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { LIST, askLink, questionLink } from "./address";
import { HORIZONS, standing } from "./words";

/** A long list opens in parts. */
const FIRST = 20;
const OPEN: PriceState[] = ["no_forecast", "running", "locked"];

/** The next day first, then the ones that are over, the last one first. */
async function loadList() {
  const all = await listPriceQuestions();
  const isOpen = ({ state }: PriceQuestion) => OPEN.includes(state);
  return { open: all.filter(isOpen), past: all.filter((q) => !isOpen(q)).reverse() };
}

export function PriceList() {
  const { data, error } = useAnswer(loadList, String(useVisits()));
  useEffect(() => {
    document.title = "Share prices · Stockme";
  }, []);
  const empty = data && data.open.length + data.past.length === 0;
  return (
    <main className={css.page}>
      <div className={css.top}>
        <div>
          <Kinds current={LIST} />
          <h1>Share prices</h1>
          <p>Will a share go up? Ask, let the agents forecast, wait, and see how close it was.</p>
        </div>
        {!empty && <ButtonLink href={askLink()}>Ask a question</ButtonLink>}
      </div>
      {error && (
        <p role="alert">
          {sentence(error.message)}
          {error.lost && " This page keeps trying."}
        </p>
      )}
      {!data && !error && <p className={css.quiet}>Loading the questions.</p>}
      {empty && (
        <section aria-label="First steps" className={css.beginning}>
          <h2>No question yet</h2>
          <p>
            Choose a company and how far ahead. The agents answer before a deadline, their forecast is
            locked, and Polymarket’s price is saved beside it if it asks the same. After the day, the
            closing price comes by itself.
          </p>
          <div>
            <ButtonLink href={askLink()}>Ask a question</ButtonLink>
          </div>
        </section>
      )}
      {data && !empty && (
        <>
          <Rows title="Open" questions={data.open}>
            No question is open.
          </Rows>
          {data.past.length > 0 && <Rows title="Past" questions={data.past} />}
        </>
      )}
    </main>
  );
}

function Rows({
  title,
  questions,
  children,
}: {
  title: string;
  questions: PriceQuestion[];
  /** Said if there are none */
  children?: string;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? questions : questions.slice(0, FIRST);
  return (
    <section aria-label={title} className={css.section}>
      <h2>{title}</h2>
      {questions.length === 0 && <p className={css.quiet}>{children}</p>}
      <ul>
        {shown.map((question) => (
          <Row key={question.id} question={question} />
        ))}
      </ul>
      {questions.length > shown.length && (
        <div>
          <Button
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {questions.length}
          </Button>
        </div>
      )}
    </section>
  );
}

function Row({ question }: { question: PriceQuestion }) {
  const { company, state, level_kind, last_close, currency } = question;
  return (
    <li>
      <a className={css.row} href={questionLink(question.id)}>
        <span className={css.name}>
          {company.name}
          <span>
            {company.ticker}, {HORIZONS[question.horizon].toLowerCase()}
          </span>
        </span>
        <span>
          Above {levelOf(question)}
          <span className={css.small}>
            {level_kind === "last_close"
              ? "the last close"
              : `last close ${perShare(last_close, currency)}`}
          </span>
        </span>
        <span>{showDay(question.day)}</span>
        <span className={css.state}>
          {standing(state, question)}
          {(state === "no_forecast" || state === "running") && (
            <span className={css.small}>Lock before {showMoment(question.lock_before)}</span>
          )}
        </span>
      </a>
    </li>
  );
}
