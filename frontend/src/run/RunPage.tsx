import { useEffect, useState } from "react";
import type { Question, Role } from "../api/types";
import { useHasScrolled, useInView, useReducedMotion } from "../lib/browser";
import { perShare } from "../lib/decimal";
import { showMoment, showWhen } from "../lib/dates";
import { askLink, questionLink } from "../prices/address";
import { GetData } from "../prices/GetData";
import { TradingHours } from "../prices/TradingHours";
import { about, ask } from "../prices/words";
import { Button } from "../ui/Button";
import { Header } from "../ui/Header";
import { TestBand, testText } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { Chat, type Message } from "./Chat";
import { DocumentDialog } from "./DocumentDialog";
import { Documents } from "./Documents";
import { EarlierRuns } from "./EarlierRuns";
import { EventPicker } from "./EventPicker";
import { FirstSteps } from "./FirstSteps";
import { Flow } from "./Flow";
import { readingOf } from "./hurdle";
import { MonthlyBudget } from "./MonthlyBudget";
import { NextStep } from "./NextStep";
import { narrate, stageOf, type Stage } from "./progress";
import css from "./RunPage.module.css";
import { Spend } from "./Spend";
import { StepPanel } from "./StepPanel";
import { useKnownModels } from "./useKnownModels";
import { FINISHED, useReveal } from "./useReveal";
import { useRunScreen, type RunScreen } from "./useRunScreen";

const PHASE: Record<Stage, string> = {
  ready: "Ready to start",
  read: "Reading",
  argue: "Arguing",
  judge: "Judging",
  locked: "Locked",
  stopped: "Stopped",
};

export function RunPage() {
  const screen = useRunScreen();
  const { kind, run, live, event, question: price, agents, busy } = screen;
  const [selected, setSelected] = useState<Role>("filings");
  const [wanted, setWanted] = useState<Question>("eps_beat");
  const [dialog, setDialog] = useState<"document" | "budget" | null>(null);
  const known = useKnownModels(agents);
  const reduced = useReducedMotion();
  const [judgesRef, judgesInView] = useInView(0.35);

  const locked = run?.status === "done";
  // Only a lock that happens before the visitor's eyes is played. Others are a picture.
  const playable = locked && live && !reduced;
  const played = useReveal(
    playable ? run.id : null,
    run?.forecasts[0]?.votes.length ?? 0,
    judgesInView,
  );
  const reveal = locked && !playable ? FINISHED : played;

  // The result is below the edge of most screens, so the page goes there when the lock scene
  // starts, and once more when the result has grown to its full size.
  const seenToEnd = live ? (run?.id ?? null) : null;
  const scrolledRef = useHasScrolled(seenToEnd);
  useEffect(() => {
    if (seenToEnd === null || !locked || scrolledRef.current) return;
    const result = document.getElementById("result");
    if (!result) return;
    // The judges above it play the scene, so they need room as well.
    const { top, bottom } = result.getBoundingClientRect();
    if (bottom <= window.innerHeight && top >= window.innerHeight * 0.4) return;
    result.scrollIntoView({ block: "end", behavior: reduced ? "auto" : "smooth" });
  }, [seenToEnd, locked, reveal.done, reduced, scrolledRef]);

  const question = run?.forecasts.some((f) => f.question === wanted)
    ? wanted
    : (run?.forecasts[0]?.question ?? wanted);

  const notes = run
    ? narrate(run, reveal.done, screen.index).filter((note) => !screen.log.some((m) => m.id === note.id))
    : [];
  const messages = [...screen.log, ...notes.map((note): Message => ({ ...note, from: "app" }))];
  if (screen.missing) {
    const text = `There is no run with the number ${screen.runId ?? ""}.`;
    messages.push({ id: `missing-${screen.runId ?? ""}`, from: "app", text });
  }

  // The models of a new draft come from the service. Until then the page knows only its own.
  const test = screen.loading ? null : testText(agents);
  const stage = stageOf(run);
  const lockedAt = run?.forecasts[0]?.locked_at;
  const phase = screen.loading
    ? "Loading the run"
    : lockedAt
      ? `Locked ${showWhen(lockedAt)}`
      : stage !== "ready"
        ? PHASE[stage]
        : !screen.chosen || screen.past
          ? ""
          : screen.hurdles.some((hurdle) => hurdle.kind !== "checking")
            ? "Not ready yet"
            : PHASE.ready;
  const waiting = busy
    ? "One moment, your click is on its way"
    : screen.asking
      ? "Working on it"
      : screen.loading
        ? "Loading the run"
        : screen.blocked && screen.trouble
          ? "Waiting for the server"
          : null;

  function select(role: Role) {
    setSelected(role);
    // Whoever opens a step wants to stay there.
    scrolledRef.current = true;
    document.getElementById("step")?.scrollIntoView({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  }

  const nextStep = {
    screen,
    onAddDocument: () => {
      setDialog("document");
    },
    onBudget: () => {
      setDialog("budget");
    },
  };
  const closeDialog = () => {
    setDialog(null);
  };

  return (
    <div className={`${css.page ?? ""} ${test === null ? "" : (css.testing ?? "")}`}>
      <Header current="Run">
        {run && <Spend run={run} />}
        <MonthlyBudget
          budget={screen.budget.data}
          open={dialog === "budget"}
          onOpen={nextStep.onBudget}
          onClose={closeDialog}
          onChange={screen.budget.reload}
        />
      </Header>
      <TestBand text={test}>
        {!run && screen.budget.data?.limit_usd === null && (
          <Button look="quiet" onClick={nextStep.onBudget}>
            Set a monthly budget for real ones
          </Button>
        )}
      </TestBand>
      <div className={css.body}>
        <div className={css.chat}>
          <Chat
            messages={messages}
            locked={screen.running}
            waiting={waiting}
            onSend={(text) => void screen.send(text)}
            {...(price && { tip: 'Try "use 9 judges" or "without news"' })}
          >
            <NextStep {...nextStep} />
          </Chat>
        </div>
        <main className={css.main}>
          <div className={css.top}>
            <div className={css.title}>
              <h1>{title(screen)}</h1>
              <p className={css.lead}>{lead(screen)}</p>
              {price && !run && screen.ahead && (
                <TradingHours country={price.company.country} className={css.lead} />
              )}
            </div>
            <div className={css.side}>
              {phase && <strong>{phase}</strong>}
              <div className={css.phone}>
                <NextStep {...nextStep} short />
              </div>
              <EventPicker
                events={screen.events.data ?? []}
                event={event}
                questions={screen.questions}
                question={price}
                disabled={busy}
                onChoose={screen.chooseEvent}
              />
              <div className={css.links}>
                {price && <a href={questionLink(price.id)}>The page of this question</a>}
                <a href={askLink((price ?? event)?.company.id)}>Ask about a share price</a>
              </div>
            </div>
          </div>
          {screen.trouble && (
            <Trouble error={screen.trouble} old={!screen.blocked && screen.chosen} onRetry={screen.retry}>
              {screen.blocked && "Until it works again, nothing can be chosen or started."}
            </Trouble>
          )}
          {screen.offline && run && (
            <p role="status" className={css.offline}>
              Connection lost. The run goes on, and this page keeps trying to reach it.
            </p>
          )}
          {screen.companies && <FirstSteps companies={screen.companies} />}
          {!screen.loading && (
            // Nothing in here leads anywhere without something to forecast. The reason stands above.
            <div className={css.work} inert={screen.blocked}>
              <Flow
                kind={kind}
                draft={agents}
                run={run}
                still={locked && !playable}
                selected={selected}
                onSelect={select}
                onJudges={screen.setJudges}
                busy={busy}
                question={question}
                onQuestion={setWanted}
                company={(price ?? event)?.company.name ?? "The company"}
                index={screen.index}
                reveal={reveal}
                gaveUp={screen.gaveUp}
                judgesRef={judgesRef}
              />
              <StepPanel
                kind={kind}
                role={selected}
                draft={agents}
                run={run}
                known={known}
                revealed={reveal.done}
                busy={busy}
                onChange={screen.edit}
                onTyping={screen.setTyping}
              />
              {screen.chosen && (
                <Documents
                  documents={screen.documents}
                  reading={readingOf(screen.check)}
                  looking={screen.check.state === "checking"}
                  leftOut={screen.leftOut}
                  disabled={busy}
                  onAdd={price ? undefined : nextStep.onAddDocument}
                  onRemove={run || price ? undefined : screen.removeDocument}
                  isNext={!run}
                >
                  {price && !run && readingOf(screen.check)?.problem === "nothing_stored" && (
                    <GetData company={price.company} missing="news" onDone={screen.checkAgain} />
                  )}
                </Documents>
              )}
            </div>
          )}
          <EarlierRuns
            kind={kind}
            runs={screen.runs}
            shown={run?.id ?? null}
            disabled={busy}
            onOpen={screen.openRun}
          />
        </main>
      </div>
      {dialog === "document" && (
        <DocumentDialog onAdd={screen.addDocument} onClose={closeDialog} />
      )}
    </div>
  );
}

function title({ kind, event, question, questionError, events, noReport }: RunScreen): string {
  if (event) return `${event.company.name}, before earnings`;
  if (question) return ask(question);
  if (kind === "price") {
    if (questionError?.status === 404) return "There is no such question";
    return questionError ? "The question cannot be shown" : "Loading the question";
  }
  if (noReport) return "There is no such report";
  if (!events.data && events.error) return "The reports cannot be loaded";
  return events.data?.length === 0 ? "No report ahead yet" : "Pick a company";
}

/** The question in one sentence, or why there is none yet. */
function lead(screen: RunScreen): string {
  const { kind, run, event, question, events, past, companies, noReport } = screen;
  if (question) return about(question, past);
  if (kind === "price") return "";
  if (event) {
    // The estimate and the date can change later. A forecast stands for what was asked.
    const { eps_estimate, currency, report_at } = run?.forecasts[0] ?? event;
    const { company } = event;
    const ask = eps_estimate
      ? `Will earnings per share beat the estimate of ${perShare(eps_estimate, currency)}?`
      : `Will the stock beat the ${company.home_index} in the first session?`;
    const when = showMoment(report_at);
    // The source names no hour, so this is the earliest one that is plausible.
    if (!run && !past && event.report_at_follows_source) {
      return `${ask} The report is expected on ${when} at the earliest, and the forecast locks before that.`;
    }
    return `${ask} The report ${past ? "came" : "comes"} on ${when}.`;
  }
  if (!events.data) return events.error ? "" : "Loading the reports ahead.";
  if (noReport) {
    return events.data.length > 0
      ? "Choose another one from the list."
      : "No report is ahead yet. They can be added on the page Reports.";
  }
  if (events.data.length > 0) return "Choose whose next report the agents should forecast.";
  return companies?.length === 0
    ? "This is a fresh start: no company has been added so far."
    : "The agents forecast a report before it comes, so they need one that is still to come.";
}
