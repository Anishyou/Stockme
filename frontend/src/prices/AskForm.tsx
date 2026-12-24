import { useEffect, useRef, useState } from "react";
import { askPrice, refusedOf } from "../api/prices";
import { listAllCompanies, listSources } from "../api/reports";
import { ApiError } from "../api/request";
import type { Company, Horizon, MarketQuestion, PriceTerms, PriceWish } from "../api/types";
import { useVisits } from "../lib/browser";
import { perShare } from "../lib/decimal";
import { isUnfinished, readNumber, type Limits } from "../lib/typedNumber";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import list from "../reports/ReportList.module.css";
import { NumberField } from "../reports/NumberField";
import { Button } from "../ui/Button";
import { Choice } from "../ui/Choice";
import { Field } from "../ui/Field";
import { LIST } from "./address";
import css from "./AskForm.module.css";
import { SwitchOn, hasPrices } from "./GetData";
import { MarketQuestions } from "./MarketQuestions";
import { Obstacle, Preview } from "./Preview";
import { usePreview } from "./usePreview";
import { HORIZONS, problemOf, type Problem } from "./words";

/** As many digits as the API takes */
const PRICE: Limits = { whole: 10, places: 4 };

const AHEAD: [Horizon, string][] = [
  ["week", "Shows soonest whether the agents are any good"],
  ["month", "Takes a month to know"],
  ["quarter", "Takes three months to know. Polymarket has nothing like it"],
];

/** Why there is no price to beat yet. The field itself says how to write one. */
function wrongPrice(typed: string): string {
  if (isUnfinished(typed) && !/\d/.test(typed)) return "Write down the price to beat first.";
  const read = readNumber(typed, PRICE);
  return read && "problem" in read
    ? `This price cannot be used. ${read.problem}`
    : "The price to beat has to be above zero.";
}

/** What to compare the closing price with */
type Way = "last_close" | "chosen" | "market";

/** What came back instead of a new question */
interface Setback extends Problem {
  /** The same question can be sent again: only the answer got lost, or its terms are new. */
  again: boolean;
}

/**
 * Asks a new question. Its last close, its exact day and its deadline come from the service,
 * and stand here before anything is stored. What is stored is exactly what stood here.
 */
export function AskForm({
  first,
  onAsked,
}: {
  /** A company that is chosen already */
  first: number | null;
  onAsked: (question: number) => void;
}) {
  const visits = String(useVisits());
  const companies = useAnswer(listAllCompanies, visits);
  const sources = useAnswer(listSources, visits).data;
  const [chosen, setChosen] = useState(first);
  const [way, setWay] = useState<Way>("last_close");
  const [horizon, setHorizon] = useState<Horizon>("week");
  const [typed, setTyped] = useState("");
  const [picked, setPicked] = useState<MarketQuestion | null>(null);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<Setback | null>(null);
  /** Terms that the service does not accept any more */
  const [old, setOld] = useState<PriceTerms | null>(null);
  const answer = useRef<HTMLDivElement>(null);
  const exact = useRef<HTMLDivElement>(null);
  const collected = useRef(false);
  useEffect(() => {
    document.title = "Ask about a share price · Stockme";
  }, []);
  useEffect(() => {
    if (problem) answer.current?.focus();
  }, [problem]);

  const known = companies.data;
  const company = known?.find((one) => one.id === chosen) ?? null;
  const sorted = known?.toSorted((a, b) => a.name.localeCompare(b.name)) ?? [];
  const read = readNumber(typed, PRICE);
  const level = read && "value" in read && /^[^-]*[1-9]/.test(read.value) ? read.value : null;

  const wish: PriceWish | null =
    way === "last_close"
      ? { horizon }
      : way === "chosen"
        ? level === null
          ? null
          : { horizon, level }
        : picked && { day: picked.day, level: picked.level };
  const missing = !company
    ? "Choose a company first."
    : wish
      ? null
      : way === "chosen"
        ? wrongPrice(typed)
        : "Pick one of Polymarket’s questions first.";

  const preview = usePreview(company, wish);
  const terms = preview.data === old || preview.error?.lost === false ? null : preview.data;
  const obstacle = company && preview.error && !terms ? problemOf(preview.error, company.name) : null;
  const isRefused = (problem !== null && !problem.again) || (obstacle !== null && !preview.error?.lost);
  useEffect(() => {
    // The button that collected the prices is gone, and the place of the keyboard with it.
    if (terms && collected.current && document.activeElement === document.body) exact.current?.focus();
    if (terms) collected.current = false;
  }, [terms]);

  function collectedNow() {
    collected.current = true;
    setProblem(null);
    setOld(terms);
    preview.reload();
  }

  /** What was wrong is being changed, so it need not stand there any longer. */
  const change = (act: () => void) => () => {
    setProblem(null);
    act();
  };

  async function send(of: Company, wanted: PriceWish, seen: PriceTerms) {
    setAsking(true);
    setProblem(null);
    try {
      onAsked((await askPrice(of.id, wanted, seen)).id);
    } catch (error) {
      const lost = error instanceof ApiError && error.lost;
      const changed = refusedOf(error)?.code === "terms_changed";
      const { text, ...rest } = problemOf(error, of.name);
      setProblem({
        ...rest,
        text: lost ? `${text} Try it again: no question is stored twice.` : text,
        again: lost || changed,
      });
      if (changed) {
        setOld(seen);
        preview.reload();
      }
      setAsking(false);
    }
  }

  return (
    <main className={list.page}>
      <div className={list.top}>
        <div>
          <a className={css.back} href={LIST}>
            All price questions
          </a>
          <h1>Will a share go up?</h1>
          <p>Choose a company and how far ahead. The app looks up the last close and the exact day.</p>
        </div>
      </div>
      {companies.error && (
        <p role="alert">
          {sentence(companies.error.message)}
          {companies.error.lost && " This page keeps trying."}
        </p>
      )}
      {!known && !companies.error && <p className={list.quiet}>Loading the companies.</p>}
      {known?.length === 0 && (
        <p>
          No company has been added so far. <a href="/reports">Add one on the page Reports</a> and come
          back here.
        </p>
      )}
      {known && known.length > 0 && (
        <form
          className={css.form}
          onSubmit={(event) => {
            event.preventDefault();
            if (!asking && company && wish && terms && !isRefused) void send(company, wish, terms);
          }}
        >
          {sources && !hasPrices(sources) && !problem?.needsPrices && !obstacle?.needsPrices && (
            <div className={css.notice}>
              <SwitchOn />
            </div>
          )}
          {/* What is being asked stays as it is until the answer is there. */}
          <fieldset className={css.choices} disabled={asking}>
            <Field label="Company">
              {(field) => (
                <select
                  {...field}
                  value={company?.id ?? ""}
                  onChange={(event) => {
                    setProblem(null);
                    setPicked(null);
                    const next = known.find((one) => one.id === Number(event.target.value));
                    setChosen(next?.id ?? null);
                    if (next?.country !== "US" && way === "market") setWay("last_close");
                  }}
                >
                  {!company && (
                    <option value="" disabled>
                      Choose one
                    </option>
                  )}
                  {sorted.map((one) => (
                    <option key={one.id} value={one.id}>
                      {one.name} ({one.ticker})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <fieldset className={css.group}>
              <legend>What do you want to know?</legend>
              <div className={css.ways}>
                <Choice
                  group="way"
                  name="Will it go up?"
                  about="The price to beat is the last close"
                  checked={way === "last_close"}
                  onChoose={change(() => {
                    setWay("last_close");
                  })}
                />
                <Choice
                  group="way"
                  name="Will it be above another price?"
                  about="You choose the price to beat"
                  checked={way === "chosen"}
                  onChoose={change(() => {
                    setWay("chosen");
                  })}
                />
                <Choice
                  group="way"
                  name="The same as Polymarket asks"
                  about={
                    company && company.country !== "US"
                      ? "Only for US shares. Polymarket asks about no others"
                      : "Then its price can be compared with the forecast"
                  }
                  disabled={company !== null && company.country !== "US"}
                  checked={way === "market"}
                  onChoose={change(() => {
                    setWay("market");
                  })}
                />
              </div>
            </fieldset>
            {way === "chosen" && (
              <NumberField
                label={`Price to beat${company ? `, in ${company.country === "US" ? "dollars" : "euros"}` : ""}`}
                hint="The close has to be above it. Exactly this price is a no."
                limits={PRICE}
                value={typed}
                show={(value) => (company ? perShare(value, company.country === "US" ? "USD" : "EUR") : value)}
                onChange={(next) => {
                  setProblem(null);
                  setTyped(next);
                }}
              />
            )}
            {way === "market" ? (
              company ? (
                <MarketQuestions
                  key={company.id}
                  company={company}
                  picked={picked}
                  onPick={(question) => {
                    setProblem(null);
                    setPicked(question);
                  }}
                />
              ) : (
                <p className={css.note}>Choose a company, and its open questions show up here.</p>
              )
            ) : (
              <fieldset className={css.group}>
                <legend>How far ahead?</legend>
                <div className={css.ways}>
                  {AHEAD.map(([ahead, about]) => (
                    <Choice
                      key={ahead}
                      group="horizon"
                      name={HORIZONS[ahead]}
                      about={about}
                      checked={horizon === ahead}
                      onChoose={change(() => {
                        setHorizon(ahead);
                      })}
                    />
                  ))}
                </div>
              </fieldset>
            )}
          </fieldset>
          {problem && company && (
            <div ref={answer} tabIndex={-1} role="alert" className={css.problem}>
              <Obstacle problem={problem} company={company} onCollected={collectedNow} />
            </div>
          )}
          <div ref={exact} tabIndex={-1} role="status" className={css.exact}>
            {company && wish && (problem === null || problem.again) && (
              <div className={obstacle ? css.problem : css.preview}>
                {terms ? (
                  <Preview question={{ ...terms, company }} />
                ) : obstacle ? (
                  <>
                    <Obstacle problem={obstacle} company={company} onCollected={collectedNow} />
                    {preview.error?.lost && <p>This page keeps trying.</p>}
                  </>
                ) : (
                  <p className={css.note}>Working out the exact question.</p>
                )}
              </div>
            )}
          </div>
          <div className={css.end}>
            <Button look="main" type="submit" idle={asking || !terms || isRefused}>
              {asking ? "Asking" : "Ask this question"}
            </Button>
            <p className={css.note}>
              {missing ??
                (isRefused
                  ? "It cannot be asked like this. The reason stands above."
                  : "Asking starts nothing and costs nothing. But a question cannot be changed or taken back later.")}
            </p>
          </div>
        </form>
      )}
    </main>
  );
}
