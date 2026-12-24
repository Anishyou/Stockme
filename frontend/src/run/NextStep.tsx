import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import { Button } from "../ui/Button";
import { costLine, Estimate } from "./Estimate";
import css from "./NextStep.module.css";
import { countingOf } from "./hurdle";
import type { RunScreen } from "./useRunScreen";

interface Props {
  screen: RunScreen;
  /** Room for one line only, next to the title on phones */
  short?: boolean;
  onAddDocument: () => void;
  onBudget: () => void;
}

const ANOTHER = {
  earnings: "Another run starts as a new draft, with a new price.",
  price: "Another run starts as a new draft, and its cost is worked out again.",
};
const TOO_LATE = {
  earnings: "The report time has passed, so this can no longer be forecast.",
  price: "The deadline of this question has passed, so it can no longer be forecast.",
};

/** The cost, what is still missing, and the button that starts or cancels a run. */
export function NextStep({ screen, short = false, onAddDocument, onBudget }: Props) {
  const { agents, check, hurdles, problem, run, running, elsewhere } = screen;
  const button = useRef<HTMLButtonElement>(null);
  const offered = screen.chosen && screen.ahead && !running && !screen.loading;
  // "Working out the cost" is said by the line about the cost.
  const missing = hurdles.filter((hurdle) => hurdle.kind !== "checking");

  const about = run ? (
    <p>{ANOTHER[screen.kind]}</p>
  ) : short ? (
    <p>{missing[0]?.text ?? costLine({ agents, check })}</p>
  ) : (
    <>
      <Estimate agents={agents} check={check} counting={countingOf(check, hurdles)} />
      {missing.map((hurdle) => (
        <p key={hurdle.text}>{hurdle.text}</p>
      ))}
    </>
  );
  /** These buttons go away when they have helped, so the keyboard moves on to the main one. */
  const helping = (act: () => void) => () => {
    button.current?.focus();
    act();
  };
  const help = offered && !run && (
    <>
      {hurdles.some((hurdle) => hurdle.kind === "budget") && (
        <Button onClick={helping(onBudget)}>Change the monthly budget</Button>
      )}
      {hurdles.some((hurdle) => hurdle.kind === "unchecked") && check.state === "failed" && (
        <Button onClick={helping(screen.checkAgain)}>Try again</Button>
      )}
      {hurdles.some((hurdle) => hurdle.kind === "repeat") && (
        <Button onClick={helping(screen.confirmRepeat)}>Run it without a score</Button>
      )}
    </>
  );
  return (
    <>
      {!short && offered && about}
      {!short && screen.past && !running && <p>{TOO_LATE[screen.kind]}</p>}
      {elsewhere !== null && (
        <p className={css.elsewhere}>
          A run of this {screen.kind === "price" ? "question" : "report"} is already on.{" "}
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
      <div className={css.buttons}>
        {(running || offered) && <MainButton {...{ screen, short, onAddDocument, button }} />}
        {help}
      </div>
      {short && offered && about}
      {/* The chat says it too, but on phones that is far below the button. */}
      {short && problem && (
        <p role="alert" className={css.problem}>
          {problem}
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
  short,
  onAddDocument,
  button,
}: Pick<Props, "screen" | "short" | "onAddDocument"> & { button: RefObject<HTMLButtonElement | null> }) {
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
        : { text: "Start the run", act: () => void screen.start(), blocked: hurdles.length > 0 };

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
      look={short || running ? "outline" : "main"}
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
