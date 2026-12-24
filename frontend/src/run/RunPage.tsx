import { useEffect, useState, type CSSProperties } from "react";
import type { Question, Role } from "../api/types";
import { useHasScrolled, useHeight, useInView, useReducedMotion } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { GetData } from "../prices/GetData";
import { about, askOn } from "../prices/words";
import { Button } from "../ui/Button";
import { Header } from "../ui/Header";
import { TestBand, testText } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { Chat, type Message } from "./Chat";
import { DocumentDialog } from "./DocumentDialog";
import { Documents } from "./Documents";
import { EarlierRuns } from "./EarlierRuns";
import { FirstSteps } from "./FirstSteps";
import { Flow } from "./Flow";
import { readingOf } from "./hurdle";
import { teamAtWork } from "./lineup";
import { MonthlyBudget } from "./MonthlyBudget";
import { NextStep } from "./NextStep";
import { narrate, stageOf, type Stage } from "./progress";
import { askAbout, reportOf } from "./question";
import css from "./RunPage.module.css";
import { Spend } from "./Spend";
import { StepPanel } from "./StepPanel";
import { useKnownModels } from "./useKnownModels";
import { FINISHED, useReveal } from "./useReveal";
import { useRunScreen, type RunScreen } from "./useRunScreen";

const PHASE: Record<Stage, string> = {
  ready: "",
  read: "Reading",
  argue: "Arguing",
  judge: "Judging",
  locked: "Locked",
  stopped: "Stopped",
};

export function RunPage() {
  const screen = useRunScreen();
  const { kind, run, live, question: price, agents, busy } = screen;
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

  // Without the agents there is no word about whether they are real, and none about their answers.
  const test = screen.loading || !screen.knowsTeam ? null : testText(agents);
  // The band stays at the top, however many lines it has. The chat beside the flow begins below it.
  const [band, bandHeight] = useHeight(45);
  const stage = stageOf(run);
  const lockedAt = run?.forecasts[0]?.locked_at;
  const phase = screen.loading
    ? "Loading the run"
    : lockedAt
      ? `Locked ${showWhen(lockedAt)}`
      : PHASE[stage];
  const waiting = busy
    ? "One moment, your click is on its way"
    : screen.asking
      ? "Working on it"
      : screen.loading
        ? "Loading the run"
        : screen.blocked && screen.trouble
          ? "Waiting for the server"
          : screen.knowsTeam
            ? null
            : "Loading the agents";

  function select(role: Role) {
    setSelected(role);
    // Whoever opens a step wants to stay there.
    scrolledRef.current = true;
    document.getElementById("step")?.scrollIntoView({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  }

  const openDocument = () => {
    setDialog("document");
  };
  const openBudget = () => {
    setDialog("budget");
  };
  const closeDialog = () => {
    setDialog(null);
  };

  return (
    <div
      className={css.page}
      style={test === null ? undefined : ({ "--band": `${bandHeight}px` } as CSSProperties)}
    >
      <Header current="Ask">
        {run && <Spend run={run} />}
        <MonthlyBudget
          budget={screen.budget.data}
          open={dialog === "budget"}
          onOpen={openBudget}
          onClose={closeDialog}
          onChange={screen.budget.reload}
        />
      </Header>
      <TestBand ref={band} text={test}>
        {!run && screen.budget.data?.limit_usd === null && (
          <Button look="quiet" onClick={openBudget}>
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
            tip={
              kind === "earnings" && screen.example
                ? `Try "${screen.example}" or "use 9 judges"`
                : 'Try "use 9 judges" or "without news"'
            }
          />
        </div>
        <main className={css.main}>
          <div>
            <h1>{title(screen)}</h1>
            <p className={css.lead}>{lead(screen)}</p>
          </div>
          <NextStep
            screen={screen}
            phase={phase}
            onAddDocument={openDocument}
            onBudget={openBudget}
          />
          {screen.trouble && (
            <Trouble
              error={screen.trouble}
              // Of a run that never loaded, nothing stands here.
              old={!screen.blocked && screen.chosen && !screen.loading}
              onRetry={screen.retry}
            >
              {screen.blocked && "Until it works again, nothing can be chosen or started."}
            </Trouble>
          )}
          {screen.offline && run && (
            <p role="status" className={css.offline}>
              Connection lost. The run goes on, and this page keeps trying to reach it.
            </p>
          )}
          {screen.companies?.length === 0 && <FirstSteps />}
          {!screen.loading && (
            // Nothing in here leads anywhere without something to forecast. The reason stands above.
            <div
              className={`${css.work ?? ""} ${screen.knowsTeam ? "" : (css.unknown ?? "")}`}
              inert={screen.blocked || !screen.knowsTeam}
            >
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
                company={screen.company?.name ?? null}
                index={screen.index}
                over={screen.over}
                countsFirst={isLater(screen)}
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
              {screen.company && (
                <Documents
                  documents={screen.documents}
                  reading={readingOf(screen.check)}
                  looking={screen.check.state === "checking"}
                  leftOut={screen.leftOut}
                  disabled={busy}
                  onAdd={price ? undefined : openDocument}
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

/** Its team had locked a forecast about the same before, and that one counts. */
const isLater = ({ run, runs }: RunScreen) =>
  runs.some(
    ({ id, status, version, counts_for }) =>
      id === run?.id && status === "done" && version !== null && counts_for.length === 0,
  );

/** A draft asks what to forecast. A run says what it is about. */
function title(screen: RunScreen): string {
  const { run, event, question, loading, trouble } = screen;
  if (loading) return "Loading the run";
  if (!run) return "What should the agents forecast?";
  if (question) return askOn(question);
  // The estimate and the date can change later. A forecast stands for what was asked.
  return event
    ? askAbout(event.company, run.forecasts[0] ?? event)
    : trouble
      ? "What this run was about cannot be shown"
      : "Loading the question";
}

function lead({ run, event, question, past, agents, knowsTeam, loading }: RunScreen): string {
  if (loading) return "";
  if (!run) return teamAtWork(agents, knowsTeam);
  if (question) return about(question, past);
  if (!event) return "";
  return reportOf(event, past, run.forecasts[0]?.report_at);
}
