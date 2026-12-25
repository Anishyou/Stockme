import { useCallback, useId, useState } from "react";
import { costOfLookBack, showSwitch, startLookBack } from "../api/lookingBack";
import { messageOf } from "../api/request";
import type { LookBacks } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { withModelNames } from "../lib/models";
import { ModelSelect } from "../run/ModelSelect";
import { isFake } from "../run/lineup";
import { useKnownModels } from "../run/useKnownModels";
import { Button } from "../ui/Button";
import css from "./LookingBack.module.css";
import { costText } from "./words";

const NOBODY: never[] = [];

interface Props {
  own: LookBacks;
  /** Those of its judges, the first of which is proposed */
  models: string[];
  onStarted: () => void;
  onNews: () => void;
}

/** It names the cost before anybody presses it. */
export function AskForOne({ own, models, onStarted, onNews }: Props) {
  const saved = useAnswer(showSwitch);
  const [chosen, setChosen] = useState<string | null>(null);
  const [typing, setTyping] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const known = useKnownModels(NOBODY);
  const about = useId();
  // The model of the switch, if it fits: a fake one explains nothing real.
  const usual = saved.data?.model;
  const fits = usual != null && isFake(usual) === own.made_up;
  const settled = saved.data !== null || saved.error !== null;
  const model = chosen ?? (settled ? ((fits ? usual : models[0]) ?? "fake:steady") : null);

  const { forecast_id: forecast } = own;
  const ask = useCallback(() => costOfLookBack(forecast, model ?? ""), [forecast, model]);
  const cost = useAnswer(model === null ? null : ask);
  const refusal = cost.data?.refusal ?? cost.error?.message ?? null;
  const ready = model !== null && cost.data !== null && refusal === null && !typing;

  async function start(by: string) {
    setSending(true);
    setProblem(null);
    try {
      await startLookBack(forecast, by);
      onStarted();
    } catch (error) {
      setProblem(messageOf(error));
    }
    setSending(false);
    // Also after a refusal: somebody else may have started one.
    onNews();
  }

  if (model === null) return null;
  return (
    <div className={css.ask}>
      <ModelSelect
        label="Which model looks back"
        value={model}
        known={known}
        disabled={sending}
        onChange={setChosen}
        onTyping={setTyping}
      />
      <Button
        look="main"
        idle={!ready || sending}
        aria-describedby={about}
        onClick={() => void start(model)}
      >
        {sending ? "Starting" : "Look back"}
      </Button>
      <div id={about} role="status" className={css.cost}>
        {cost.data ? <p>{costText(cost.data, model)}</p> : !refusal && <p>Working out the cost.</p>}
        {refusal && <p>{sentence(withModelNames(refusal))}</p>}
        {isFake(model) && !own.made_up && (
          <p>For a real forecast, that only shows how it looks. The Lab does not count it as real.</p>
        )}
      </div>
      {problem && (
        <p role="alert" className={css.failed}>
          {sentence(withModelNames(problem))}
        </p>
      )}
    </div>
  );
}

/** Closed at first, so that nobody asks the service for a cost that nobody wants to know. */
export function AskAgain(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className={css.more}
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary>Look back again</summary>
      {open && (
        <div className={css.again}>
          <p className={css.quiet}>
            The newest one is shown and counted. This one stays below it. One by a real model always
            goes before one by a test model.
          </p>
          <AskForOne {...props} />
        </div>
      )}
    </details>
  );
}
