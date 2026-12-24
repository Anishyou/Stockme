import type { Country, EpsBasis } from "../api/types";
import { Field } from "../ui/Field";
import { FROM } from "./words";
import css from "./Form.module.css";

/** Which figure a number is about. Estimate, forecast and result have to agree on it. */
export interface Measure {
  basis: EpsBasis | "";
  currency: string;
}

export const HOME_CURRENCY: Record<Country, string> = { US: "USD", DE: "EUR" };

const NAMES: Record<EpsBasis, string> = {
  adjusted: "Adjusted (non-GAAP)",
  gaap: "GAAP",
  ifrs: "IFRS",
};

interface Props {
  value: Measure;
  onChange: (measure: Measure) => void;
  /** Why it cannot change. Without a reason, it can. */
  fixed?: string | null;
  hint: string;
  /** Where the company is at home */
  country?: Country | undefined;
}

export function MeasureFields({ value, onChange, fixed = null, hint, country }: Props) {
  const written = value.currency.trim();
  const usual = country && HOME_CURRENCY[country];
  const odd = fixed === null && usual && written.length === 3 && written !== usual;
  return (
    <div className={css.pair}>
      <Field label="Basis" hint={fixed ?? hint}>
        {(field) => (
          <select
            {...field}
            required
            disabled={fixed !== null}
            value={value.basis}
            onChange={(event) => {
              onChange({ ...value, basis: event.target.value as EpsBasis });
            }}
          >
            <option value="" disabled>
              Choose one
            </option>
            {(Object.keys(NAMES) as EpsBasis[]).map((basis) => (
              <option key={basis} value={basis}>
                {NAMES[basis]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field
        label="Currency"
        {...(odd && {
          hint: `Companies from ${FROM[country]} usually report in ${usual}. ${written} is fine if this one does.`,
        })}
      >
        {(field) => (
          <input
            {...field}
            required
            disabled={fixed !== null}
            pattern="\s*[A-Za-z]{3}\s*"
            title="Three letters, such as EUR or USD"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            value={value.currency}
            onChange={(event) => {
              onChange({ ...value, currency: event.target.value.toUpperCase() });
            }}
          />
        )}
      </Field>
    </div>
  );
}
