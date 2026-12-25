import type { Agent, Role, Run, SubjectKind } from "../api/types";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Findings } from "./Findings";
import { groupOf } from "./group";
import { MOST_BY_HAND, NAMES, jobOf, modelsOf, setCount, setModel } from "./lineup";
import { ModelSelect } from "./ModelSelect";
import { NumberInput } from "./NumberInput";
import css from "./StepPanel.module.css";
import { count } from "../lib/words";
import { modelName } from "../lib/models";

/** More rows than this are easier to set by chat. */
const ROWS = 25;

interface Props {
  kind: SubjectKind;
  role: Role;
  draft: Agent[];
  run: Run | null;
  /** Models to choose from */
  known: string[];
  /** Whether the lock scene has ended, so that answers may be shown */
  revealed: boolean;
  /** A start or cancel is on its way */
  busy: boolean;
  onChange: (agents: Agent[]) => void;
  /** The name of a model is being written, or not any more */
  onTyping: (open: boolean) => void;
}

/** Why nothing can be changed here. What the agents ran on stands with what they found. */
function ofRun(isOn: boolean, size: number) {
  if (size === 0) {
    return isOn
      ? "Left out of this run."
      : "Left out of this run. To add it, prepare another run.";
  }
  return isOn
    ? "The team can change again when this run has ended."
    : `${count(size, "agent")} in this run. To change the team, prepare another run.`;
}

/** The step that was clicked: its models and number of agents, and what it found. */
export function StepPanel(props: Props) {
  const { kind, role, draft, run, known, revealed, busy, onChange, onTyping } = props;
  const { agents, ran } = groupOf(role, draft, run);
  const disabled = busy;
  const size = agents.length;
  const models = modelsOf(agents);
  const fewest = role === "judge" ? 1 : 0;
  const resize = (count: number) => {
    onChange(setCount(draft, role, count));
  };

  return (
    <section id="step" aria-label="Selected step" className={css.panel}>
      <div className={css.head}>
        <div className={css.about}>
          <h2>{NAMES[role]}</h2>
          <p>{jobOf(role, kind)}</p>
          {run && <p>{ofRun(run.status === "running", size)}</p>}
        </div>
        {!run && <Field label="Agents">
          {(field) => (
            <div className={css.stepper}>
              <Button
                look="round"
                aria-label="One agent fewer"
                disabled={disabled}
                idle={size <= fewest}
                onClick={() => {
                  resize(size - 1);
                }}
              >
                −
              </Button>
              <NumberInput
                key={role}
                {...field}
                className={`${field.className} ${css.number ?? ""}`}
                min={fewest}
                max={MOST_BY_HAND}
                value={size}
                disabled={disabled}
                onCommit={resize}
              />
              <Button
                look="round"
                aria-label="One agent more"
                disabled={disabled}
                idle={size >= MOST_BY_HAND}
                onClick={() => {
                  resize(size + 1);
                }}
              >
                +
              </Button>
            </div>
          )}
        </Field>}
        {!run && size > 0 && (
          <div className={css.model}>
            <ModelSelect
              key={role}
              label="Model"
              value={models.length === 1 ? (models[0] ?? "") : null}
              known={known}
              disabled={disabled}
              onTyping={onTyping}
              onChange={(model) => {
                onChange(setModel(draft, role, model));
              }}
            />
          </div>
        )}
      </div>
      {size > 1 && !run && (
        <details className={css.each}>
          <summary>Choose a model for each one</summary>
          <div className={css.rows}>
            {agents.slice(0, ROWS).map((agent, place) => (
              <ModelSelect
                key={place}
                label={`Agent ${place + 1}`}
                value={agent.model}
                known={known}
                disabled={disabled}
                onTyping={onTyping}
                onChange={(model) => {
                  onChange(setModel(draft, role, model, place));
                }}
              />
            ))}
          </div>
          {size > ROWS && (
            <p className={css.rest}>
              The other {size - ROWS} use {models.map(modelName).join(", ")}.
            </p>
          )}
        </details>
      )}
      {run && ran && ran.length > 0 && <Findings agents={ran} run={run} revealed={revealed} />}
    </section>
  );
}
