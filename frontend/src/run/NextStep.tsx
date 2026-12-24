import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import { HowTo, keysIn } from "../connect/HowTo";
import { showMoment } from "../lib/dates";
import { askLink, questionLink } from "../prices/address";
import { GetData } from "../prices/GetData";
import { Obstacle } from "../prices/Preview";
import { TradingHours } from "../prices/TradingHours";
import { about, askOn, problemOf } from "../prices/words";
import { addLink } from "../reports/address";
import { Button } from "../ui/Button";
import { AskRow } from "./AskRow";
import { costLine, Estimate } from "./Estimate";
import { countingOf, warningsOf } from "./hurdle";
import css from "./NextStep.module.css";
import { askAbout, reportOf } from "./question";
import type { RunScreen } from "./useRunScreen";

interface Props {
  screen: RunScreen;
  /** Where a run stands, in a word or two. It takes the place of the choices. */
  phase: string;
  onAddDocument: () => void;
  onBudget: () => void;
}

const TOO_LATE = {
  earnings: "The report time has passed, so this can no longer be forecast.",
  price: "The deadline of this question has passed, so it can no longer be forecast.",
};

/**
 * What to forecast and the button that starts it, in one row. Below it stand the exact question
 * with its cost, or what is still missing and what helps.
 */
export function NextStep({ screen, phase, onAddDocument, onBudget }: Props) {
  const { hurdles, problem, run, running, elsewhere, kind, check, agents } = screen;
  const button = useRef<HTMLButtonElement>(null);
  const offered = screen.chosen && screen.ahead && !running && !screen.loading;
  /** These buttons go away when they have helped, so the keyboard moves on to the main one. */
  const helping = (act: () => void) => () => {
    button.current?.focus();
    act();
  };
  const has = (kind: (typeof hurdles)[number]["kind"]) => hurdles.find((hurdle) => hurdle.kind === kind);
  const keys = keysIn(has("key")?.text ?? "");
  // Nothing may say that it counts next to the note that it cannot.
  const counting = offered && !screen.aloneSpent ? countingOf(check, hurdles) : null;
  return (
    <section aria-label="What to forecast" className={css.ask}>
      <div className={css.row}>
        {run || screen.loading ? <strong className={css.phase}>{phase}</strong> : <AskRow screen={screen} />}
        {(running || (!screen.past && !screen.loading)) && (
          <MainButton {...{ screen, onAddDocument, button }} />
        )}
      </div>
      {!run && !screen.loading && (
        <div role="status" className={css.missing}>
          <Line screen={screen} />
          {/* The line above says already that the cost is being worked out. */}
          {offered && hurdles.map(({ kind, text }) => kind !== "checking" && <p key={text}>{text}</p>)}
          {offered && warningsOf(check).map((warning) => <p key={warning}>{warning}</p>)}
          {counting && <p>{counting}</p>}
          {offered && screen.knowsTeam && screen.aloneNote && <p>{screen.aloneNote}</p>}
        </div>
      )}
      {elsewhere !== null && (
        <p>
          A run of this {kind === "price" ? "question" : "report"} is already on.{" "}
          <Button
            look="quiet"
            disabled={screen.busy}
            onClick={() => {
              screen.openRun(elsewhere);
            }}
          >
            Show it
          </Button>
        </p>
      )}
      {offered && !run && (
        <div className={css.buttons}>
          {has("budget") && (
            <Button onClick={helping(onBudget)}>
              {screen.budget.data?.limit_usd === null ? "Set" : "Change"} the monthly budget
            </Button>
          )}
          {has("unchecked") && check.state === "failed" && (
            <Button onClick={helping(screen.checkAgain)}>Try again</Button>
          )}
          {has("repeat") && (
            <Button onClick={helping(screen.confirmRepeat)}>Run it without a score</Button>
          )}
          {keys.length > 0 && <HowTo topics={keys} />}
        </div>
      )}
      {problem && (
        <p role="alert" className={css.problem}>
          {problem}
        </p>
      )}
      {run && !running && (
        <div className={css.more}>
          <a href="/">Ask something else</a>
        </div>
      )}
      {!run && !screen.loading && (
        <div className={css.more}>
          {offered && (
            <details>
              <summary>Details</summary>
              <div className={css.details}>
                <Facts screen={screen} />
                <Estimate agents={agents} check={check} />
              </div>
            </details>
          )}
          {screen.question && <a href={questionLink(screen.question.id)}>The page of this question</a>}
          {kind === "price" && <a href={askLink(screen.company?.id)}>Ask about another price</a>}
        </div>
      )}
    </section>
  );
}

/** One line: the exact question with its agents and their cost, or why there is none yet. */
function Line({ screen }: { screen: RunScreen }) {
  const { kind, event, company, terms, question, refusal, agents, knowsTeam, check } = screen;
  if (refusal && company) {
    return (
      <>
        <Obstacle problem={problemOf(refusal, company.name)} company={company} onCollected={screen.lookAgain} />
        {refusal.lost && <p>This page keeps trying.</p>}
      </>
    );
  }
  if (kind === "earnings" && company && !event && screen.knowsReports) {
    return (
      <>
        <p>
          No report date of {company.name} is known yet, so there is nothing to forecast.{" "}
          <a href={addLink(company.id)}>Add an earnings date</a>
        </p>
        <GetData company={company} missing="dates" onDone={screen.lookAgain} />
      </>
    );
  }
  const asked = question ?? (terms && company && { ...terms, company });
  const exact = asked ? askOn(asked) : event ? `${askAbout(event.company, event)} ${reportOf(event, screen.past)}` : null;
  return (
    <p className={css.line}>
      {exact === null
        ? pending(screen)
        : `${exact} ${screen.past ? TOO_LATE[kind] : knowsTeam ? costLine({ agents, check }) : "Loading the agents."}`}
    </p>
  );
}

/** Why there is no question yet, if nothing is wrong */
function pending({ kind, questionError, noReport, companies, company, named, trouble }: RunScreen): string {
  if (questionError?.status === 404) return "There is no such question. Choose a company to ask about.";
  if (noReport) return "There is no such report. Choose a company to forecast.";
  if (trouble) return "";
  if (named) return kind === "price" ? "Loading the question." : "Loading the report.";
  if (!companies) return "Loading the companies.";
  if (companies.length === 0) return "";
  if (!company) return "Choose a company first.";
  return kind === "price" ? "Working out the exact question." : "Loading the reports ahead.";
}

/** What else belongs to the question. The line has room only for the question itself. */
function Facts({ screen: { event, question, terms, company } }: { screen: RunScreen }) {
  if (event) {
    const when = showMoment(event.report_at);
    return (
      <p>
        {event.report_at_follows_source
          ? // The source names no hour, so this is the earliest one that is plausible.
            `The report is expected on ${when} at the earliest, and the forecast locks before that.`
          : `The report comes on ${when}, and the forecast has to lock before that.`}
      </p>
    );
  }
  const asked = question ?? (terms && company && { ...terms, company });
  if (!asked) return null;
  return (
    <>
      <p>{about(asked, false)}</p>
      <TradingHours country={asked.company.country} />
      {!question && (
        <p>
          Pressing start stores this question for good. It cannot be changed or deleted later, and it
          stays on the page Forecasts.
        </p>
      )}
    </>
  );
}

interface Step {
  text: string;
  act: () => void;
  blocked?: boolean;
  /** Only opens a dialog, so a press too early does no harm */
  harmless?: boolean;
}

/** So long after its meaning has changed, a press was still meant for what it was before. */
const SETTLE = 1000;

/**
 * Always the same button, so that the keyboard stays on it while its meaning changes. It
 * never goes from cancel to start: after a run it only leads back to a draft.
 */
function MainButton({
  screen,
  onAddDocument,
  button,
}: Pick<Props, "screen" | "onAddDocument"> & { button: RefObject<HTMLButtonElement | null> }) {
  const { run, running, busy, hurdles } = screen;
  const step: Step = running
    ? { text: "Cancel the run", act: () => void screen.cancel() }
    : run
      ? {
          text: "Prepare another run",
          act: () => {
            screen.edit(screen.agents);
          },
        }
      : hurdles[0]?.kind === "document"
        ? { text: "Add a document", act: onAddDocument, harmless: true }
        : { text: "Start the run", act: () => void screen.start(), blocked: !screen.chosen || hurdles.length > 0 };

  const [settled, setSettled] = useState(step.text);
  useEffect(() => {
    if (settled === step.text) return;
    const timer = setTimeout(() => {
      setSettled(step.text);
    }, SETTLE);
    return () => {
      clearTimeout(timer);
    };
  }, [settled, step.text]);
  const tooEarly = settled !== step.text && !step.harmless;

  return (
    <Button
      ref={button}
      look={running ? "outline" : "main"}
      idle={busy || step.blocked === true || tooEarly}
      onClick={step.act}
      onKeyDown={(key: KeyboardEvent) => {
        if (key.repeat && key.key === "Enter") key.preventDefault();
      }}
    >
      {step.text}
    </Button>
  );
}
