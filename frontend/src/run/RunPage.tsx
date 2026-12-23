import { useState, type MouseEvent } from "react";
import type { Question, Role } from "../api/types";
import { useInView, useReducedMotion } from "../lib/browser";
import { perShare } from "../lib/decimal";
import { showMoment, showWhen } from "../lib/dates";
import { Button } from "../ui/Button";
import { Header } from "../ui/Header";
import { Chat, type Message } from "./Chat";
import { DocumentDialog } from "./DocumentDialog";
import { Documents } from "./Documents";
import { EarlierRuns } from "./EarlierRuns";
import { costLine, Estimate } from "./Estimate";
import { EventPicker } from "./EventPicker";
import { Flow } from "./Flow";
import { isFake } from "./lineup";
import { MonthlyBudget } from "./MonthlyBudget";
import { narrate, stageOf, type Stage } from "./progress";
import css from "./RunPage.module.css";
import { Spend } from "./Spend";
import { StepPanel } from "./StepPanel";
import { useKnownModels } from "./useKnownModels";
import { FINISHED, useReveal } from "./useReveal";
import { useRunScreen } from "./useRunScreen";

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
  const { run, live, event, agents, documents } = screen;
  const [selected, setSelected] = useState<Role>("filings");
  const [wanted, setWanted] = useState<Question>("eps_beat");
  const [adding, setAdding] = useState(false);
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
  const question = run?.forecasts.some((f) => f.question === wanted)
    ? wanted
    : (run?.forecasts[0]?.question ?? wanted);

  const notes = run
    ? narrate(run, reveal.done).filter((note) => !screen.log.some((m) => m.id === note.id))
    : [];
  const messages = [...screen.log, ...notes.map((note): Message => ({ ...note, from: "app" }))];
  if (screen.missing) {
    const text = `There is no run with the number ${screen.runId ?? ""}.`;
    messages.push({ id: `missing-${screen.runId ?? ""}`, from: "app", text });
  }

  const running = run?.status === "running";
  const stage = stageOf(run);
  const lockedAt = run?.forecasts[0]?.locked_at;
  const phase = screen.loading
    ? "Loading the run"
    : lockedAt
      ? `Locked ${showWhen(lockedAt)}`
      : stage === "ready" && !event
        ? ""
        : PHASE[stage];
  const index = event?.company.home_index ?? "index";
  const refusal = screen.check?.can_start === false ? screen.check.reason : null;
  const figures = { agents, figures: screen.check?.estimate ?? null, checking: screen.checking };

  /**
   * Start and cancel take each other's place. The second half of a double click must not
   * cancel the run that the first half started, or start one after a cancel.
   */
  const once = (act: () => Promise<void>) => (click: MouseEvent) => {
    if (click.detail < 2) void act();
  };

  /** The one next step. There is always at most one. */
  function action(look: "main" | "outline") {
    if (screen.loading) return null;
    if (running) {
      return (
        <Button disabled={screen.busy} onClick={once(screen.cancel)}>
          Cancel the run
        </Button>
      );
    }
    if (!event || !screen.ahead) return null;
    if (screen.needsDocuments) {
      return (
        <Button
          look={look}
          onClick={() => {
            setAdding(true);
          }}
        >
          Add a document
        </Button>
      );
    }
    return (
      <Button
        look={look}
        disabled={screen.busy || refusal !== null}
        onClick={once(screen.start)}
      >
        {run ? "Run it again" : "Start the run"}
      </Button>
    );
  }

  function select(role: Role) {
    setSelected(role);
    document.getElementById("step")?.scrollIntoView({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  }

  return (
    <div className={css.page}>
      <Header current="Run">
        {run && <Spend run={run} />}
        <MonthlyBudget budget={screen.budget.data} onChange={screen.budget.reload} />
      </Header>
      <div className={css.body}>
        <div className={css.chat}>
          <Chat messages={messages} locked={running} onSend={(text) => void screen.send(text)}>
            {event && screen.ahead && !running && !screen.loading && (
              <>
                <Estimate {...figures} />
                {refusal && <p>{refusal}</p>}
                {screen.needsDocuments && <p>The agents need at least one document to read.</p>}
              </>
            )}
            {action("main")}
          </Chat>
        </div>
        <main className={css.main}>
          <div className={css.top}>
            <div className={css.title}>
              <h1>{event ? `${event.company.name}, before earnings` : "Pick a company"}</h1>
              <p className={css.lead}>{lead(screen)}</p>
              {event && agents.every((agent) => isFake(agent.model)) && (
                <p className={css.lead}>Fake agents: every answer here is made up.</p>
              )}
            </div>
            <div className={css.side}>
              {phase && <strong>{phase}</strong>}
              <div className={css.phone}>
                {action("outline")}
                {event && screen.ahead && !running && <span>{refusal ?? costLine(figures)}</span>}
              </div>
              <EventPicker
                events={screen.events.data ?? []}
                event={event}
                onChoose={screen.chooseEvent}
              />
            </div>
          </div>
          {screen.offline && (
            <p role="status" className={css.offline}>
              Connection lost. The run goes on, and this page keeps trying to reach it.
            </p>
          )}
          {!screen.loading && (
            <>
              <Flow
                draft={agents}
                run={run}
                still={locked && !playable}
                selected={selected}
                onSelect={select}
                onJudges={screen.setJudges}
                question={question}
                onQuestion={setWanted}
                index={index}
                reveal={reveal}
                judgesRef={judgesRef}
              />
              <StepPanel
                role={selected}
                draft={agents}
                run={run}
                known={known}
                revealed={reveal.done}
                onChange={screen.edit}
              />
              {event && (
                <Documents
                  documents={run ? run.documents : documents}
                  onAdd={() => {
                    setAdding(true);
                  }}
                  onRemove={run ? undefined : screen.removeDocument}
                />
              )}
            </>
          )}
          {screen.eventId !== null && (
            <EarlierRuns
              key={screen.eventId}
              event={screen.eventId}
              shown={run?.id ?? null}
              version={screen.version}
              onOpen={screen.openRun}
            />
          )}
        </main>
      </div>
      {adding && (
        <DocumentDialog
          onAdd={screen.addDocument}
          onClose={() => {
            setAdding(false);
          }}
        />
      )}
    </div>
  );
}

/** The question in one sentence, or why there is none yet. */
function lead({ event, events }: ReturnType<typeof useRunScreen>): string {
  if (event) {
    const { eps_estimate, currency, report_at, company } = event;
    const ask = eps_estimate
      ? `Will earnings per share beat the estimate of ${perShare(eps_estimate, currency)}?`
      : `Will the stock beat the ${company.home_index} in the first session?`;
    return `${ask} The report comes on ${showMoment(report_at)}.`;
  }
  if (events.error) return events.error.message;
  if (!events.data) return "Loading the reports ahead.";
  return events.data.length > 0
    ? "Choose whose next report the agents should forecast."
    : "No company has a report ahead yet. Once one is added, it shows up here.";
}
