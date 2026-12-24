import { isUnfinished, looksLikeThousands, readNumber, type Limits } from "../lib/typedNumber";
import { Field } from "../ui/Field";

/** As many digits as the API stores */
export const EPS: Limits = { whole: 10, places: 4 };
export const PERCENT: Limits = { whole: 6, places: 4 };

interface Props {
  label: string;
  hint: string;
  value: string;
  onChange: (typed: string) => void;
  limits: Limits;
  /** How the page writes such a number */
  show: (value: string) => string;
  required?: boolean;
  /** What the field began with. As long as it says that, the hint stays. */
  before?: string;
}

/**
 * A number with a comma or a point. The field says how it was read, so that 1.234 is not
 * taken for one thousand by anybody.
 */
export function NumberField({
  label,
  hint,
  value,
  onChange,
  limits,
  show,
  required = false,
  before = "",
}: Props) {
  return (
    <Field label={label} hint={(value !== before && howRead(value, limits, show)) || hint}>
      {(field) => (
        <input
          {...field}
          // No keyboard for numbers only: on an iPhone it has no minus.
          autoComplete="off"
          spellCheck={false}
          required={required}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
      )}
    </Field>
  );
}

/** Null while there is nothing to say yet */
function howRead(typed: string, limits: Limits, show: Props["show"]): string | null {
  const read = readNumber(typed, limits);
  if (read === null) return null;
  if ("problem" in read) return isUnfinished(typed) ? null : read.problem;
  if (looksLikeThousands(typed)) {
    const large = typed.replace(/[.,\s]/g, "");
    return `Read as ${show(read.value)}, with a decimal point. For thousands, write ${large}.`;
  }
  return `Read as ${show(read.value)}`;
}
