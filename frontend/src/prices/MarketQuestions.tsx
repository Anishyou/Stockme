import { useCallback } from "react";
import { listMarketQuestions } from "../api/prices";
import type { Company, MarketQuestion } from "../api/types";
import { showWeekday } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { Choice } from "../ui/Choice";
import css from "./AskForm.module.css";
import { questionLink } from "./address";
import { HORIZONS, explain } from "./words";

/** For a reason that this page does not know */
const CLOSED = "These cannot be asked here any more.";

interface Props {
  company: Company;
  picked: MarketQuestion | null;
  onPick: (question: MarketQuestion) => void;
}

const same = (a: MarketQuestion, b: MarketQuestion | null) => a.day === b?.day && a.level === b.level;

/**
 * What Polymarket asks about closes of this share, to ask exactly the same. Whoever saw its
 * prices could choose or judge a question by them, so nothing here ever shows one. That is
 * also why a failure has words of its own and none of the service's.
 */
export function MarketQuestions({ company, picked, onPick }: Props) {
  const ask = useCallback(
    () => listMarketQuestions(company.id).catch(() => "failed" as const),
    [company.id],
  );
  const { data, reload } = useAnswer(ask);
  if (data === null) {
    return (
      <p role="status" className={css.note}>
        Looking up what Polymarket asks about {company.name}.
      </p>
    );
  }
  if (data === "failed") {
    return (
      <div role="alert" className={css.failed}>
        <p>Polymarket’s questions could not be loaded. The other two ways to ask still work.</p>
        <Button onClick={reload}>Try again</Button>
      </div>
    );
  }
  if (data.length === 0) {
    return (
      <p role="status" className={css.note}>
        Polymarket has no open question about closing prices of {company.name} right now.
      </p>
    );
  }
  const open = data.filter((question) => question.can_ask);
  const closed = data.filter((question) => !question.can_ask);
  const days = [...new Set(open.map((question) => question.day))].sort();
  return (
    <div className={css.market}>
      <p className={css.note}>
        Its prices stay hidden here until your forecast is locked, so that they cannot sway the choice.
      </p>
      {open.length === 0 && <p>None of its open questions can be asked here any more.</p>}
      {days.map((day) => {
        const ofDay = open.filter((question) => question.day === day);
        const horizon = ofDay[0]?.horizon;
        return (
          <fieldset key={day} className={css.group}>
            <legend>
              {showWeekday(day)}
              {horizon && `, ${HORIZONS[horizon].toLowerCase()} ahead`}
            </legend>
            <div className={css.levels}>
              {ofDay.map((question) =>
                question.question_id === null ? (
                  <Choice
                    key={question.level}
                    group="market"
                    name={`Above ${perShare(question.level, "USD")}`}
                    about={question.traded ? undefined : "Nobody has traded it yet"}
                    checked={same(question, picked)}
                    onChoose={() => {
                      onPick(question);
                    }}
                  />
                ) : (
                  <a key={question.level} className={css.asked} href={questionLink(question.question_id)}>
                    Above {perShare(question.level, "USD")}
                    <span>Asked already</span>
                  </a>
                ),
              )}
            </div>
          </fieldset>
        );
      })}
      {closed.length > 0 && (
        <details>
          <summary>{count(closed.length, "question")} cannot be asked here</summary>
          <ul className={css.closed}>
            {[...new Set(closed.map(({ code }) => explain(code, company.name)?.text ?? CLOSED))].map((why) => (
              <li key={why}>{why}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
