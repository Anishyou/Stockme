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
import { costText, refusalText } from "./words";

const NOBODY: never[] = [];

interface Props {
  own: LookBacks;
  /** Those of its judges, the first of which is proposed */
  models: string[];
  onStarted: () => void;
  /** With the reason, or with null once somebody tries again */
  onRefused: (problem: string | null) => void;
  onNews: () => void;
}

/** It names the cost before anybody presses it. */
export function AskForOne({ own, models, onStarted, onRefused, onNews }: Props) {
  const saved = useAnswer(showSwitch);
  const [chosen, setChosen] = useState<string | null>(null);
  const [typing, setTyping] = useState(false);
  const [sending, setSending] = useState(false);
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
  const refusal = cost.data?.refusal ?? null;
  const most = cost.data?.refusal ? null : (cost.data?.at_most_usd ?? null);

  async function start(by: string, atMost: string) {
    setSending(true);
    onRefused(null);
    try {
      await startLookBack(forecast, by, atMost);
      onStarted();
    } catch (error) {
      onRefused(messageOf(error));
      cost.reload();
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
        className={css.start}
        idle={most === null || typing || sending}
        aria-describedby={about}
        onClick={() => {
          if (most !== null) void start(model, most);
        }}
      >
        {sending ? "Starting" : "Look back"}
      </Button>
      <div id={about} role="status" className={css.cost}>
        {refusal ? (
          <p className={css.warn}>{refusalText(refusal)}</p>
        ) : cost.data ? (
          <p>{costText(cost.data, model)}</p>
        ) : cost.error ? (
          <p className={css.warn}>{sentence(withModelNames(cost.error.message))}</p>
        ) : (
          <p>Working out the cost.</p>
        )}
        {isFake(model) && !own.made_up && (
          <p>For a real forecast, that only shows how it looks. The Lab does not count it as real.</p>
        )}
      </div>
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
            The new answer is shown and counted instead of this one. This one moves to “Earlier
            answers”. A test model never replaces a real one.
          </p>
          <AskForOne {...props} />
        </div>
      )}
    </details>
  );
}
