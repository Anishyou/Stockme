import { useCallback, useId, useRef, useState } from "react";
import { costOfEach, setSwitch, showSwitch } from "../api/lookingBack";
import { messageOf } from "../api/request";
import type { LookBackSwitch } from "../api/types";
import { useVisits } from "../lib/browser";
import { showMoment } from "../lib/dates";
import { modelName, withModelNames } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { ModelSelect } from "../run/ModelSelect";
import { useKnownModels } from "../run/useKnownModels";
import { Button } from "../ui/Button";
import { Trouble } from "../ui/Trouble";
import css from "./InLab.module.css";
import { costText } from "./words";

const NOBODY: never[] = [];

/** The switch for looking back without a press. Off until the owner wants it. */
export function ByItself() {
  const { data, error, reload } = useAnswer(showSwitch, String(useVisits()));
  return (
    <div className={css.switch}>
      <h3>Look back by itself</h3>
      {error && <Trouble what="The switch" error={error} old={data !== null} onRetry={reload} />}
      {data && <Choice saved={data} onSaved={reload} />}
    </div>
  );
}

function Choice({ saved, onSaved }: { saved: LookBackSwitch; onSaved: () => void }) {
  const known = useKnownModels(NOBODY);
  const [chosen, setChosen] = useState<string | null>(null);
  const [typing, setTyping] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const about = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const model = chosen ?? saved.model ?? "fake:steady";
  const ask = useCallback(() => costOfEach(model), [model]);
  const cost = useAnswer(ask).data;
  const blocked = sending || typing || cost === null;
  const isOther = saved.is_on && model !== saved.model;

  async function save(isOn: boolean) {
    setSending(true);
    setProblem(null);
    try {
      await setSwitch(isOn, isOn ? model : (saved.model ?? model));
      onSaved();
    } catch (error) {
      setProblem(messageOf(error));
    }
    setSending(false);
  }

  return (
    <>
      <p role="status">
        <strong>{saved.is_on ? "It is on." : "It is off."}</strong> {stateOf(saved)}
      </p>
      {saved.problem && <p className={css.few}>One has to wait. {sentence(withModelNames(saved.problem))}</p>}
      <div className={css.choice}>
        <ModelSelect
          label="Which model looks back"
          value={model}
          known={known}
          disabled={sending}
          onChange={setChosen}
          onTyping={setTyping}
        />
        <div className={css.buttons}>
          {isOther && (
            <Button
              idle={blocked}
              aria-describedby={about}
              onClick={() => {
                // This button goes away once it has done its work.
                toggle.current?.focus();
                void save(true);
              }}
            >
              Use this model
            </Button>
          )}
          <Button
            ref={toggle}
            idle={saved.is_on ? sending : blocked}
            aria-describedby={about}
            onClick={() => void save(!saved.is_on)}
          >
            {saved.is_on ? "Switch off" : "Switch on"}
          </Button>
        </div>
      </div>
      <div id={about} className={css.small}>
        <p>{cost ? costText(cost, model, true) : "Working out the cost."}</p>
        {cost?.refusal && <p>{sentence(withModelNames(cost.refusal))}</p>}
        <p>
          It covers one forecast per question, the one that stands for our agents, and tries once. It
          waits until the day after the result is over, so that the news of that day is there.
        </p>
      </div>
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(withModelNames(problem))}
        </p>
      )}
    </>
  );
}

function stateOf({ is_on: isOn, model, since }: LookBackSwitch): string {
  if (!isOn || !model || !since) {
    return "You look back with the button on the page of a forecast. If you switch it on, it only covers results that are recorded from then on.";
  }
  return `${modelName(model)} looks back on results that were recorded after ${showMoment(since)}.`;
}
