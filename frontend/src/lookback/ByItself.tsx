import { useCallback, useId, useRef, useState } from "react";
import { showBudget } from "../api/budget";
import { costOfEach, setSwitch, showSwitch } from "../api/lookingBack";
import { messageOf } from "../api/request";
import type { LookBackRefusal, LookBackSwitch } from "../api/types";
import { useVisits } from "../lib/browser";
import { showMoment } from "../lib/dates";
import { isMore, usdUp } from "../lib/decimal";
import { modelName, withModelNames } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { capital, sentence } from "../lib/words";
import { ModelSelect } from "../run/ModelSelect";
import { MonthlyBudget } from "../run/MonthlyBudget";
import { useKnownModels } from "../run/useKnownModels";
import { Button } from "../ui/Button";
import { State } from "../ui/State";
import { Trouble } from "../ui/Trouble";
import css from "./InLab.module.css";
import { costText, leftText, refusalText } from "./words";

const NOBODY: never[] = [];

/** The switch for looking back without a press. Off until the owner wants it. */
export function ByItself() {
  const { data, error, reload } = useAnswer(showSwitch, String(useVisits()));
  const title = useId();
  return (
    <section aria-labelledby={title} className={css.switch}>
      <div className={css.title}>
        <h2 id={title}>Look back by itself</h2>
        <span role="status">{data && <Pill saved={data} />}</span>
      </div>
      {error && <Trouble what="The switch" error={error} old={data !== null} onRetry={reload} />}
      {data && <Choice saved={data} onSaved={reload} />}
    </section>
  );
}

function Pill({ saved: { is_on: isOn, problem } }: { saved: LookBackSwitch }) {
  if (!isOn) return <span className={css.off}>Off</span>;
  return problem ? <State tone="warn">Waiting</State> : <State tone="good">On</State>;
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
  const { data: cost, error, reload } = useAnswer(ask);
  const refusal = cost?.refusal ?? null;
  const blocked = sending || typing || cost === null || refusal !== null;
  const isOther = saved.is_on && model !== saved.model;

  async function save(isOn: boolean) {
    setSending(true);
    setProblem(null);
    try {
      await setSwitch(isOn, isOn ? model : (saved.model ?? model));
      onSaved();
    } catch (error) {
      setProblem(messageOf(error));
      reload();
    }
    setSending(false);
  }

  return (
    <>
      <p>{stateOf(saved)}</p>
      {saved.problem && <Waiting problem={saved.problem} />}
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
        <div role="status">
          {refusal ? (
            <p className={css.warn}>{refusalText(refusal)}</p>
          ) : cost ? (
            <p>{costText(cost, model, true)}</p>
          ) : error ? (
            <p className={css.warn}>{sentence(withModelNames(error.message))}</p>
          ) : (
            <p>Working out the cost.</p>
          )}
        </div>
        <p>
          For each question it looks back on one forecast only, that of your first team. If that
          fails, it does not try again by itself; the button still works.
        </p>
        <p>
          It starts once the day after the result is over. If news are collected every day, it waits
          for those of that day as well, until six days after the result at most.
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

/** What is due and cannot start. For a short budget, with the way to more of it. */
function Waiting({ problem }: { problem: LookBackRefusal }) {
  const { data: budget, reload } = useAnswer(showBudget, String(useVisits()));
  const [open, setOpen] = useState(false);
  if (!problem.shortage && problem.code !== "no_budget") {
    return <p className={css.warn}>A result is waiting. {sentence(withModelNames(problem.text))}</p>;
  }
  return (
    <div className={css.waiting}>
      <p className={css.warn}>A result is waiting. {waitingFor(problem, budget)}</p>
      <MonthlyBudget
        budget={budget}
        besideRun={false}
        open={open}
        onOpen={() => {
          setOpen(true);
        }}
        onClose={() => {
          setOpen(false);
        }}
        onChange={reload}
      />
    </div>
  );
}

/** The service only looks every few minutes, so the budget of this moment goes before the one
 * that it met then. */
function waitingFor(
  { shortage, text }: LookBackRefusal,
  budget: { limit_usd: string | null; left_usd: string } | null,
): string {
  const now = budget && budget.limit_usd !== null ? { limit_usd: budget.limit_usd, left_usd: budget.left_usd } : shortage;
  if (!now) return `${sentence(text)} It starts by itself once there is one.`;
  if (!shortage) return "It looks again within a few minutes whether there is room.";
  if (!isMore(shortage.needed_usd, now.left_usd)) {
    return "There is room for it now, so it starts by itself within a few minutes.";
  }
  return `${capital(leftText(now))}, and a look back can cost ${usdUp(shortage.needed_usd)}. It starts by itself once there is room.`;
}

function stateOf({ is_on: isOn, model, since }: LookBackSwitch): string {
  if (!isOn || !model || !since) {
    return "You look back with the button on the page of a forecast. If you switch it on, it only covers results that are recorded from then on.";
  }
  return `${modelName(model)} looks back on results that were recorded after ${showMoment(since)}.`;
}
