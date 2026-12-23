import { useState } from "react";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import css from "./ModelSelect.module.css";

const OTHER = "other";
const MIXED = "mixed";
/** As the API wants it, such as openrouter:vendor/model */
const PATTERN = "[a-z0-9]+:[A-Za-z0-9._:\\/@\\-]+";

interface Props {
  label: string;
  /** Null if a group uses several */
  value: string | null;
  known: string[];
  disabled?: boolean;
  onChange: (model: string) => void;
}

export function ModelSelect({ label, value, known, disabled = false, onChange }: Props) {
  const [typing, setTyping] = useState(false);

  if (typing) {
    return (
      <form
        className={css.other}
        onSubmit={(event) => {
          event.preventDefault();
          const model = new FormData(event.currentTarget).get("model");
          if (typeof model === "string") onChange(model.trim());
          setTyping(false);
        }}
      >
        <Field label={label} hint="Provider, colon, name">
          {(field) => (
            <input
              {...field}
              name="model"
              autoFocus
              required
              maxLength={200}
              pattern={PATTERN}
              title="Such as openrouter:vendor/model"
              placeholder="openrouter:vendor/model"
              autoCapitalize="off"
              autoComplete="off"
              spellCheck={false}
            />
          )}
        </Field>
        <div className={css.buttons}>
          <Button type="submit">Use it</Button>
          <Button
            look="quiet"
            onClick={() => {
              setTyping(false);
            }}
          >
            Back
          </Button>
        </div>
      </form>
    );
  }
  const options = value !== null && !known.includes(value) ? [value, ...known] : known;
  return (
    <Field label={label}>
      {(field) => (
        <select
          {...field}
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
            <option key={model}>{model}</option>
          ))}
          <option value={OTHER}>Another model…</option>
        </select>
      )}
    </Field>
  );
}
