import { useEffect, useId, useRef, useState } from "react";
import { listProviders } from "../api/runs";
import { modelName } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import css from "./ModelSelect.module.css";

const OTHER = "other";
const MIXED = "mixed";
/** As the API wants it, such as anthropic:claude-opus-5-6 */
const PATTERN = "[a-z0-9]+:[A-Za-z0-9._:\\/@\\-]+";

interface Props {
  label: string;
  /** Null if a group uses several */
  value: string | null;
  known: string[];
  disabled?: boolean;
  onChange: (model: string) => void;
  /** The name of another model is being written, or not any more */
  onTyping: (open: boolean) => void;
}

export function ModelSelect({ label, value, known, disabled = false, onChange, onTyping }: Props) {
  const [typing, setTyping] = useState(false);
  /** The field was left by its own buttons, so the focus goes to the list in its place. */
  const [takeFocus, setTakeFocus] = useState(false);

  if (typing) {
    return (
      <OtherModel
        label={label}
        onTyping={onTyping}
        onDone={(model, leftBy) => {
          if (model) onChange(model);
          setTakeFocus(leftBy === "button");
          setTyping(false);
        }}
      />
    );
  }
  const options = value !== null && !known.includes(value) ? [value, ...known] : known;
  return (
    <Field label={label}>
      {(field) => (
        <select
          {...field}
          autoFocus={takeFocus}
          value={value ?? MIXED}
          disabled={disabled}
          onChange={(event) => {
            if (event.target.value === OTHER) setTyping(true);
            else onChange(event.target.value);
          }}
        >
          {value === null && (
            <option value={MIXED} disabled>
              Different models
            </option>
          )}
          {options.map((model) => (
            <option key={model} value={model} title={model}>
              {modelName(model)}
            </option>
          ))}
          <option value={OTHER}>Another model…</option>
        </select>
      )}
    </Field>
  );
}

/** Says that nobody offers this model, as soon as its provider is written. */
function strangerIn(model: string, providers: string[] | null): string | null {
  const [provider = "", ...rest] = model.trim().split(":");
  if (!providers || providers.length === 0 || rest.length === 0 || provider === "") return null;
  if (providers.includes(provider)) return null;
  return `There is no provider "${provider}" here. A model starts with ${providers.slice(0, -1).join(", ")} or ${providers.at(-1) ?? ""}.`;
}

/**
 * Counts as soon as it is left with a whole name in it. As long as it is open nothing can
 * start, because the run would not use the model that stands here.
 */
function OtherModel({
  label,
  onTyping,
  onDone,
}: Pick<Props, "label" | "onTyping"> & {
  /** With the name, or null to keep the old one */
  onDone: (model: string | null, leftBy: "button" | "going on") => void;
}) {
  useEffect(() => {
    onTyping(true);
    return () => {
      onTyping(false);
    };
  }, [onTyping]);

  const providers = useAnswer(listProviders).data;
  const [name, setName] = useState("");
  const unknown = strangerIn(name, providers);
  const input = useRef<HTMLInputElement>(null);
  const notice = useId();
  // With this, the form cannot be sent, and leaving the field does not take the name.
  useEffect(() => {
    input.current?.setCustomValidity(unknown ?? "");
  }, [unknown]);

  const written = (form: HTMLFormElement) => {
    const model = new FormData(form).get("model");
    return typeof model === "string" ? model.trim() : "";
  };

  return (
    <form
      className={css.other}
      onSubmit={(event) => {
        event.preventDefault();
        onDone(written(event.currentTarget), "button");
      }}
      onBlur={({ currentTarget: form }) => {
        // Only a moment later it is clear where the focus went. Somebody who looks up a name in
        // another window keeps it here.
        queueMicrotask(() => {
          if (!form.isConnected || form.contains(document.activeElement)) return;
          const model = written(form);
          if (model === "") onDone(null, "going on");
          else if (form.checkValidity()) onDone(model, "going on");
        });
      }}
    >
      <Field label={label} hint="Provider, colon, name">
        {(field) => (
          <input
            {...field}
            ref={input}
            name="model"
            value={name}
            onChange={(event) => {
              setName(event.target.value);
            }}
            aria-invalid={unknown !== null}
            aria-describedby={[field["aria-describedby"], unknown && notice].filter(Boolean).join(" ")}
            autoFocus
            required
            maxLength={200}
            pattern={PATTERN}
            title="Such as anthropic:claude-opus-5-6 or openrouter:vendor/model"
            placeholder="anthropic:claude-opus-5-6"
            autoCapitalize="off"
            autoComplete="off"
            spellCheck={false}
          />
        )}
      </Field>
      <p id={notice} role="status" className={css.problem}>
        {unknown}
      </p>
      <div className={css.buttons}>
        <Button type="submit">Use it</Button>
        <Button
          look="quiet"
          onClick={() => {
            onDone(null, "button");
          }}
        >
          Back
        </Button>
      </div>
    </form>
  );
}
