import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { EarningsEvent, Forecast, NewResult, Question, Result } from "../api/types";
import { perShare, trimmed } from "../lib/decimal";
import { capital } from "../lib/words";
import { readNumber } from "../lib/typedNumber";
import { webAddress } from "../lib/webAddress";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import css from "./Form.module.css";
import { MeasureFields, type Measure } from "./MeasureFields";
import { EPS, NumberField, PERCENT } from "./NumberField";
import { lookFor, saysTheSame, store, type Stored } from "./recorded";
import { useSave } from "./useSave";
import { BASIS, change as signed, factsOf } from "./words";

const LONGEST_REASON = 1000;
/** So long after the review has come up, a press was still meant for the button before it. */
const SETTLE = 800;

interface Props {
  event: EarningsEvent;
  question: Question;
  /** The one that counts now, which this corrects. Null for the first one. */
  current: Result | null;
  /** The forecast on the page, to say early if a result could not score it */
  forecast: Forecast | null;
  /** The history may have changed */
  onNews: () => void;
  onClose: () => void;
}

/** What the fields hold */
interface Typed {
  first: string;
  second: string;
  measure: Measure;
  source: string;
}

const STILL_LOST =
  "The answer got lost, so it is not clear whether this is stored. Look again before you send it once more.";
const NOT_THERE =
  "The answer got lost, and this is not in the history. You can store it again. The page looks there once more before it sends it.";

/**
 * Records what really happened, or corrects it. Results cannot be deleted, so what was typed
 * is shown once more before anything is sent.
 */
export function ResultDialog({ event, question, current, forecast, onNews, onClose }: Props) {
  const eps = question === "eps_beat";
  const fieldsOf = (result: Result | null): Typed => ({
    first: trimmed((eps ? result?.reported_eps : result?.share_change_pct) ?? ""),
    second: trimmed(result?.index_change_pct ?? ""),
    measure: {
      basis: result?.eps_basis ?? forecast?.eps_basis ?? event.eps_basis,
      currency: result?.currency ?? forecast?.currency ?? event.currency,
    },
    source: result?.source_url ?? "",
  });
  /**
   * The one that this corrects: what the person saw when the form opened, and not what the
   * page has loaded since. The API refuses the correction if another one is newer.
   */
  const [seen, setSeen] = useState(current);
  const [typed, setTyped] = useState(() => fieldsOf(current));
  const [reason, setReason] = useState("");
  /** What will be sent, once it is up for review */
  const [review, setReview] = useState<NewResult | null>(null);
  /** An answer got lost. Nobody knows yet whether the result is stored, or it was not there. */
  const [lost, setLost] = useState<"unclear" | "missing" | null>(null);
  /** It was stored although no answer said so */
  const [found, setFound] = useState(false);
  const { saving, problem, setProblem, forget, save } = useSave();
  // The button that was pressed is gone after each of these steps, and the focus with it.
  const form = useRef<HTMLFormElement>(null);
  const comesBack = useRef(false);
  useLayoutEffect(() => {
    if (review) comesBack.current = true;
    else if (comesBack.current) form.current?.focus();
  }, [review]);
  const index = seen?.index_name ?? event.company.home_index;
  const { first, second, measure, source } = typed;
  const change = (part: Partial<Typed>) => {
    setTyped((before) => ({ ...before, ...part }));
  };

  function check() {
    const [a, b] = [readNumber(first, eps ? EPS : PERCENT), readNumber(second, PERCENT)];
    const url = webAddress(source.trim());
    if (!a || (!eps && !b)) return;
    if ("problem" in a) {
      setProblem(`${eps ? "Reported earnings per share" : "Change of the share"}: ${a.problem}`);
    } else if (!eps && b && "problem" in b) {
      setProblem(`Change of the index: ${b.problem}`);
    } else if (!eps && b && "value" in b && [a.value, b.value].some((v) => Number(v) < -100)) {
      setProblem("Nothing can lose more than 100 percent.");
    } else if (url === null) {
      setProblem("The source address has to start with https:// or http://.");
    } else {
      const about = {
        source_url: url,
        ...(seen && { reason: reason.trim(), corrects: seen.number }),
      };
      const next: NewResult = eps
        ? {
            question: "eps_beat",
            reported_eps: a.value,
            eps_basis: measure.basis === "" ? event.eps_basis : measure.basis,
            currency: measure.currency.trim(),
            ...about,
          }
        : {
            question: "beats_index",
            share_change_pct: a.value,
            index_change_pct: b && "value" in b ? b.value : "0",
            ...about,
          };
      if (seen && saysTheSame(seen, next)) {
        setProblem("This is what is stored already.");
      } else {
        setProblem(null);
        setReview(next);
      }
    }
  }

  /** Back to the form, which now corrects the newer one. What nobody touched follows it. */
  function lookAgain(newer: Result) {
    const [old, now] = [fieldsOf(seen), fieldsOf(newer)];
    // A figure, what it measures and where it comes from belong together, so they are never
    // mixed from two results.
    const sameFacts =
      first === old.first &&
      second === old.second &&
      measure.basis === old.measure.basis &&
      measure.currency === old.measure.currency;
    if (sameFacts && seen) {
      setTyped({ ...now, source: source === old.source ? now.source : source });
    }
    // A try whose answer got lost can have arrived after all, and be the new one itself.
    const mine = lost
      ? "It may be your own first try, whose answer got lost."
      : "Nothing of yours is stored.";
    setSeen(newer);
    setLost(null);
    setReview(null);
    setProblem(
      `Meanwhile another result has been recorded: ${factsOf(newer)}. ${mine} Look at the new one first. If it is wrong, say why and correct it.`,
    );
  }

  function settle(stored: Stored) {
    onNews();
    if (stored.is === "stored" || (stored.is === "there" && lost === null)) {
      onClose();
    } else if (stored.is === "there") {
      setFound(true);
    } else if (stored.is === "overtaken") {
      lookAgain(stored.by);
    } else {
      setLost(stored.is);
      setProblem(stored.is === "unclear" ? STILL_LOST : NOT_THERE);
    }
  }

  const send = (result: NewResult) =>
    save(async () => {
      if (lost === "unclear") {
        settle(await lookFor(event.id, result));
        return;
      }
      try {
        settle(await store(event.id, result, lost !== null));
      } catch (error) {
        setReview(null);
        throw error;
      }
    });

  const title = seen ? "Correct the result" : eps ? "What was reported" : "The first session";
  if (found) {
    return (
      <Dialog title="It is stored" onClose={onClose}>
        <div className={css.form}>
          <p role="status" className={css.lead}>
            It had arrived, only the answer got lost. It is in the history once.
          </p>
          <div className={css.buttons}>
            <Button look="main" autoFocus onClick={onClose}>
              Done
            </Button>
          </div>
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog title={title} busy={saving} onClose={onClose}>
      {review ? (
        <Review
          typed={review}
          index={index}
          replaces={seen}
          forecast={forecast}
          saving={saving}
          unsure={lost === "unclear"}
          problem={problem}
          onBack={() => {
            setProblem(null);
            setReview(null);
          }}
          onSend={() => void send(review)}
        />
      ) : (
        <form
          ref={form}
          tabIndex={-1}
          className={css.form}
          onChange={forget}
          onSubmit={(submit) => {
            submit.preventDefault();
            check();
          }}
        >
          {eps ? (
            <>
              <NumberField
                label="Reported earnings per share"
                hint={
                  forecast?.eps_estimate && forecast.eps_basis
                    ? `The forecast was about ${perShare(forecast.eps_estimate, forecast.currency)}, ${BASIS[forecast.eps_basis]}. Take the same figure from the report.`
                    : "A loss has a minus, such as -0.20."
                }
                value={first}
                onChange={(first) => {
                  change({ first });
                }}
                limits={EPS}
                show={(value) => perShare(value, measure.currency)}
                before={fieldsOf(seen).first}
                required
              />
              <MeasureFields
                value={measure}
                onChange={(measure) => {
                  change({ measure });
                }}
                hint="Which figure this is. Filled in as the forecast or the report has it."
              />
            </>
          ) : (
            <>
              <p className={css.lead}>
                The first session that could react to the report, from the close before it to its own
                close. Wait until that session has ended.
              </p>
              <div className={css.pair}>
                <NumberField
                  label="Change of the share, in percent"
                  hint="Such as 3.25 or -1.2"
                  value={first}
                  onChange={(first) => {
                    change({ first });
                  }}
                  limits={PERCENT}
                  show={signed}
                  before={fieldsOf(seen).first}
                  required
                />
                <NumberField
                  label={`Change of the ${index}, in percent`}
                  hint="In the same session"
                  value={second}
                  onChange={(second) => {
                    change({ second });
                  }}
                  limits={PERCENT}
                  show={signed}
                  before={fieldsOf(seen).second}
                  required
                />
              </div>
            </>
          )}
          <Field label="Source address" hint="Where anybody can look it up">
            {(field) => (
              <input
                {...field}
                type="url"
                required
                maxLength={2000}
                placeholder="https://"
                value={source}
                onChange={(event) => {
                  change({ source: event.target.value });
                }}
              />
            )}
          </Field>
          {seen && (
            <Field label="Why it is corrected" hint="Stays in the history, beside what it corrects">
              {(field) => (
                <textarea
                  {...field}
                  className={`${field.className} ${css.short ?? ""}`}
                  required
                  maxLength={LONGEST_REASON}
                  value={reason}
                  onChange={(event) => {
                    setReason(event.target.value);
                  }}
                />
              )}
            </Field>
          )}
          {problem && <Problem>{problem}</Problem>}
          <div className={css.buttons}>
            <Button look="main" type="submit">
              Check it once more
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

const Problem = ({ children }: { children: ReactNode }) => (
  <p role="alert" className={css.problem}>
    {children}
  </p>
);

interface ReviewProps {
  typed: NewResult;
  index: string;
  /** The result that this corrects */
  replaces: Result | null;
  forecast: Forecast | null;
  saving: boolean;
  unsure: boolean;
  problem: string | null;
  onBack: () => void;
  onSend: () => void;
}

function Review({
  typed,
  index,
  replaces,
  forecast,
  saving,
  unsure,
  problem,
  onBack,
  onSend,
}: ReviewProps) {
  const box = useRef<HTMLDivElement>(null);
  const since = useRef(0);
  // The keyboard lands on what there is to read, not on the button that stores it.
  useLayoutEffect(() => {
    since.current = Date.now();
    box.current?.focus();
  }, []);

  const apart = forecast !== null && whyApart(typed, index, forecast);

  return (
    <div ref={box} tabIndex={-1} className={css.review} role="group" aria-label="Check before storing">
      <p className={css.lead}>
        This will be stored for good. It cannot be deleted, only corrected, and then both stay in
        the history.
      </p>
      <dl className={css.facts}>
        {typed.question === "eps_beat" ? (
          <>
            <Fact name="Reported">
              <strong>{perShare(String(typed.reported_eps), typed.currency)}</strong> per share
            </Fact>
            <Fact name="Basis">{capital(BASIS[typed.eps_basis])}</Fact>
            <Fact name="Currency">{typed.currency}</Fact>
            {forecast?.eps_estimate && forecast.eps_basis && (
              <Fact name="Estimate in the forecast">
                {perShare(forecast.eps_estimate, forecast.currency)}, {BASIS[forecast.eps_basis]}
              </Fact>
            )}
          </>
        ) : (
          <>
            <Fact name="Share">
              <strong>{signed(String(typed.share_change_pct))}</strong>
            </Fact>
            <Fact name={index}>
              <strong>{signed(String(typed.index_change_pct))}</strong>
            </Fact>
          </>
        )}
        {replaces && (
          <Fact name="Instead of">
            {factsOf(replaces)}
            {replaces.source_url !== typed.source_url && <p>{replaces.source_url}</p>}
          </Fact>
        )}
        <Fact name="Source">{typed.source_url}</Fact>
        {typed.reason && <Fact name="Reason">{typed.reason}</Fact>}
      </dl>
      {apart && <p className={css.note}>{apart}</p>}
      {problem && <Problem>{problem}</Problem>}
      <div className={css.buttons}>
        <Button
          look="main"
          idle={saving}
          onClick={() => {
            if (Date.now() - since.current >= SETTLE) onSend();
          }}
        >
          {saving ? "One moment" : unsure ? "Look again" : "Store it for good"}
        </Button>
        <Button idle={saving || unsure} onClick={onBack}>
          Change something
        </Button>
      </div>
    </div>
  );
}

/** Why the forecast on the page could not be scored with this result. The API decides later. */
function whyApart(typed: NewResult, index: string, forecast: Forecast): string | null {
  if (typed.question === "beats_index") {
    return forecast.index_name === index
      ? null
      : `The forecast is about the ${forecast.index_name ?? "index"}, so this result cannot score it.`;
  }
  return typed.eps_basis === forecast.eps_basis && typed.currency === forecast.currency
    ? null
    : "The forecast is on another basis or in another currency, so this result cannot score it.";
}

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div>
    <dt>{name}</dt>
    <dd>{children}</dd>
  </div>
);
