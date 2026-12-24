import { useRef, type KeyboardEvent, type MouseEvent, type RefObject } from "react";
import { Button } from "../ui/Button";
import { costLine, Estimate } from "./Estimate";
import css from "./NextStep.module.css";
import { alreadySaid } from "./serviceWords";
import type { RunScreen } from "./useRunScreen";

interface Props {
  screen: RunScreen;
  /** Room for one line only, next to the title on phones */
  short?: boolean;
  onAddDocument: () => void;
  onBudget: () => void;
}

const ANOTHER = "Another run may read other documents than this one, so it starts with a new draft.";
const TOO_LATE = "The report time has passed, so this can no longer be forecast.";

/** The cost, what is still missing, and the button that starts or cancels a run. */
export function NextStep({ screen, short = false, onAddDocument, onBudget }: Props) {
  const { agents, check, hurdles, prepared, problem, running } = screen;
  const button = useRef<HTMLButtonElement>(null);
  const offered = screen.event !== null && screen.ahead && !running && !screen.loading;
  // "Working out the cost" is said by the line about the cost.
  const missing = hurdles.filter(
    (hurdle) => hurdle.kind !== "checking" && !alreadySaid(problem, hurdle.text),
  );

  const about = !prepared ? (
    <p>{ANOTHER}</p>
  ) : short ? (
    <p>{missing[0]?.text ?? costLine({ agents, check })}</p>
  ) : (
    <>
      <Estimate agents={agents} check={check} hurdles={hurdles} />
      {missing.map((hurdle) => (
        <p key={hurdle.text}>{hurdle.text}</p>
      ))}
    </>
  );
  const main = (running || offered) && (
    <MainButton {...{ screen, short, onAddDocument, button }} />
  );
  /** These buttons go away when they have helped, so the keyboard moves on to the main one. */
  const helping = (act: () => void) => () => {
    button.current?.focus();
    act();
  };
  const help = offered && prepared && (
    <>
      {hurdles.some((hurdle) => hurdle.kind === "budget") && (
        <Button onClick={helping(onBudget)}>Change the monthly budget</Button>
      )}
      {hurdles.some((hurdle) => hurdle.kind === "unchecked") && check.state === "failed" && (
        <Button onClick={helping(screen.checkAgain)}>Try again</Button>
      )}
    </>
  );
  return (
    <>
      {!short && offered && about}
      {!short && screen.past && !running && <p>{TOO_LATE}</p>}
      <div className={css.buttons}>
        {main}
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

/**
 * Always the same button, so that the keyboard stays on it while its meaning changes. It
 * is never really disabled for the same reason, it only does nothing.
 */
function MainButton({
  screen,
  short,
  onAddDocument,
  button,
}: Pick<Props, "screen" | "short" | "onAddDocument"> & { button: RefObject<HTMLButtonElement | null> }) {
  const { run, running, busy, hurdles, prepared } = screen;
  const step = running
    ? { text: "Cancel the run", act: () => void screen.cancel() }
    : !prepared
      ? {
          text: "Prepare another run",
          act: () => {
            screen.edit(screen.agents);
          },
        }
      : hurdles[0]?.kind === "document"
        ? { text: "Add a document", act: onAddDocument }
        : {
            text: run ? "Run it again" : "Start the run",
            act: () => void screen.start(),
            blocked: hurdles.length > 0,
          };
  const blocked = busy || step.blocked === true;
  return (
    <Button
      ref={button}
      look={short || running ? "outline" : "main"}
      aria-disabled={blocked}
      // Start and cancel take each other's place. The second half of a double click, or a
      // key that is held down, must not undo what the first has done.
      onClick={(click: MouseEvent) => {
        if (!blocked && click.detail < 2) step.act();
      }}
      onKeyDown={(key: KeyboardEvent) => {
        if (key.repeat && key.key === "Enter") key.preventDefault();
      }}
    >
      {step.text}
    </Button>
  );
}
