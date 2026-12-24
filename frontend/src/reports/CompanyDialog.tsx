import { useState } from "react";
import { addCompany } from "../api/reports";
import type { Company, Country } from "../api/types";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import css from "./Form.module.css";
import { useSave } from "./useSave";

export const COUNTRIES: Record<Country, string> = {
  US: "United States, against the S&P 500",
  DE: "Germany, against the DAX",
};

interface Props {
  onAdded: (company: Company) => void;
  onClose: () => void;
}

export function CompanyDialog({ onAdded, onClose }: Props) {
  const [name, setName] = useState("");
  const [ticker, setTicker] = useState("");
  const [country, setCountry] = useState<Country | "">("");
  const [isin, setIsin] = useState("");
  const { saving, problem, forget, save } = useSave();

  function add() {
    if (country === "") return;
    void save(async () => {
      const company = await addCompany({
        name: name.trim(),
        ticker: ticker.trim(),
        country,
        ...(isin.trim() && { isin: isin.trim() }),
      });
      onAdded(company);
    });
  }

  return (
    <Dialog title="Add a company" busy={saving} onClose={onClose}>
      <form
        className={css.form}
        onChange={forget}
        onSubmit={(event) => {
          event.preventDefault();
          add();
        }}
      >
        <Field label="Name">
          {(field) => (
            <input
              {...field}
              required
              pattern=".*\S.*"
              maxLength={200}
              autoComplete="off"
              value={name}
              onChange={(event) => {
                setName(event.target.value);
              }}
            />
          )}
        </Field>
        <div className={css.pair}>
          <Field label="Country">
            {(field) => (
              <select
                {...field}
                required
                value={country}
                onChange={(event) => {
                  setCountry(event.target.value as Country);
                }}
              >
                <option value="" disabled>
                  Choose one
                </option>
                {(Object.keys(COUNTRIES) as Country[]).map((code) => (
                  <option key={code} value={code}>
                    {COUNTRIES[code]}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Ticker" hint="At its home exchange, such as SAP">
            {(field) => (
              <input
                {...field}
                required
                pattern="\s*[A-Za-z0-9.\-]{1,12}\s*"
                title="Up to 12 letters, digits, points and hyphens"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                value={ticker}
                onChange={(event) => {
                  setTicker(event.target.value);
                }}
              />
            )}
          </Field>
        </div>
        <Field label="ISIN, if you have it" hint="Keeps a company from being added twice">
          {(field) => (
            <input
              {...field}
              pattern="\s*[A-Za-z]{2}[A-Za-z0-9]{9}[0-9]\s*"
              title="Two letters, nine letters or digits, and a digit, such as DE0007164600"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              value={isin}
              onChange={(event) => {
                setIsin(event.target.value);
              }}
            />
          )}
        </Field>
        <p className={css.note}>A company cannot be changed or removed here later.</p>
        {problem && (
          <p role="alert" className={css.problem}>
            {problem}
          </p>
        )}
        <div className={css.buttons}>
          <Button look="main" type="submit" idle={saving}>
            {saving ? "Saving" : "Add the company"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
