import { useState } from "react";
import { addReport, changeReport } from "../api/reports";
import type { Company, EarningsEvent, EpsBasis } from "../api/types";
import { perShare, trimmed } from "../lib/decimal";
import { showMoment } from "../lib/dates";
import { readNumber } from "../lib/typedNumber";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { changesTo, newMeasure } from "./changes";
import css from "./Form.module.css";
import { HOME_CURRENCY, MeasureFields, type Measure } from "./MeasureFields";
import { MomentField, instant, momentFrom } from "./MomentField";
import { EPS, NumberField } from "./NumberField";
import { useSave } from "./useSave";

const PARTS: Record<string, string> = {
  Q1: "First quarter (Q1)",
  Q2: "Second quarter (Q2)",
  Q3: "Third quarter (Q3)",
  Q4: "Fourth quarter (Q4)",
  H1: "First half (H1)",
  H2: "Second half (H2)",
  FY: "Full year (FY)",
};

const TIME_HINT =
  "If only the day is known, take the earliest time that is plausible. A forecast has to lock before it.";
const ESTIMATE_HINT = "What analysts expect. Leave it empty while there is none.";
const BASIS_HINT = "Which figure the estimate means. The result has to be the same one.";

interface NewProps {
  companies: Company[];
  /** The one that it is for, if that is known already */
  company: Company | null;
  onAdded: (event: EarningsEvent) => void;
  onClose: () => void;
}

export function NewReportDialog({ companies, company: first, onAdded, onClose }: NewProps) {
  const [company, setCompany] = useState(first);
  const [year, setYear] = useState("");
  const [part, setPart] = useState("");
  const [moment, setMoment] = useState(momentFrom(null));
  const [estimate, setEstimate] = useState("");
  const [basis, setBasis] = useState<EpsBasis | "">("");
  /** Null until it is typed. Until then, the company's home decides. */
  const [currency, setCurrency] = useState<string | null>(null);
  const { saving, problem, setProblem, forget, save } = useSave();
  const measure: Measure = {
    basis,
    currency: currency ?? (company ? HOME_CURRENCY[company.country] : ""),
  };
  const at = instant(moment);

  function add() {
    const read = readNumber(estimate, EPS);
    if (!company || basis === "") return;
    if (!at) {
      setProblem("This report time does not exist there. Choose another one.");
    } else if (read && "problem" in read) {
      setProblem(`Estimate: ${read.problem}`);
    } else {
      void save(async () => {
        const event = await addReport(company.id, {
          period: `${year.trim()}-${part}`,
          report_at: at.toISOString(),
          ...(read && { eps_estimate: read.value }),
          eps_basis: basis,
          currency: measure.currency.trim(),
        });
        onAdded(event);
      });
    }
  }

  return (
    <Dialog title="Add an earnings date" busy={saving} onClose={onClose}>
      <form
        className={css.form}
        onChange={forget}
        onSubmit={(event) => {
          event.preventDefault();
          add();
        }}
      >
        <Field label="Company">
          {(field) => (
            <select
              {...field}
              required
              value={company?.id ?? ""}
              onChange={(event) => {
                const id = Number(event.target.value);
                setCompany(companies.find((c) => c.id === id) ?? null);
              }}
            >
              <option value="" disabled>
                Choose one
              </option>
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.ticker})
                </option>
              ))}
            </select>
          )}
        </Field>
        <div className={css.pair}>
          <Field
            label="Fiscal year"
            hint="As the company counts it. Microsoft’s report of January 2027 is Q2 of 2027."
          >
            {(field) => (
              <input
                {...field}
                required
                inputMode="numeric"
                autoComplete="off"
                pattern="\s*20[0-9]{2}\s*"
                title="A year such as 2027"
                value={year}
                onChange={(event) => {
                  setYear(event.target.value);
                }}
              />
            )}
          </Field>
          <Field label="Period" hint="The company’s own fiscal quarter. It cannot be changed later.">
            {(field) => (
              <select
                {...field}
                required
                value={part}
                onChange={(event) => {
                  setPart(event.target.value);
                }}
              >
                <option value="" disabled>
                  Choose one
                </option>
                {Object.entries(PARTS).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        <MomentField before={null} value={moment} onChange={setMoment} hint={TIME_HINT} />
        <InThePast at={at} />
        <NumberField
          label="Estimate of earnings per share"
          hint={ESTIMATE_HINT}
          value={estimate}
          onChange={setEstimate}
          limits={EPS}
          show={(value) => perShare(value, measure.currency)}
        />
        <MeasureFields
          value={measure}
          onChange={(next) => {
            setBasis(next.basis);
            if (next.currency !== measure.currency) setCurrency(next.currency);
          }}
          hint={BASIS_HINT}
          country={company?.country}
        />
        <div className={css.footer}>
          {problem && (
            <p role="alert" className={css.problem}>
              {problem}
            </p>
          )}
          <div className={css.buttons}>
            <Button look="main" type="submit" idle={saving}>
              {saving ? "Saving" : "Add the date"}
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}

function InThePast({ at }: { at: Date | null }) {
  const [now] = useState(() => new Date());
  if (!at || at > now) return null;
  return <p className={css.note}>This time has passed, so no agent can forecast this report any more.</p>;
}

interface ChangeProps {
  event: EarningsEvent;
  /** A report time to begin with, in place of the one it has */
  proposed?: string | null;
  /** It has runs or results, so its basis and currency stay */
  used: boolean;
  /** When the forecasts that count have locked. None may lock after the report. */
  locks: string[];
  onChanged: () => void;
  onClose: () => void;
}

export function ChangeReportDialog({ event, proposed = null, used, locks, onChanged, onClose }: ChangeProps) {
  // A source can change the report while the form is open. Compared with how it was then,
  // only what somebody typed is different, and only that is sent.
  const [opened] = useState(event);
  const [moment, setMoment] = useState(momentFrom(proposed ?? opened.report_at));
  const [estimate, setEstimate] = useState(trimmed(opened.eps_estimate ?? ""));
  const [measure, setMeasure] = useState<Measure>({
    basis: opened.eps_basis,
    currency: opened.currency,
  });
  const [keeps, setKeeps] = useState(false);
  const { saving, problem, setProblem, forget, save } = useSave();

  const at = instant(moment);
  // The field knows no seconds, so what looks the same is the same.
  const untouched = moment.wall === momentFrom(opened.report_at, moment.zone).wall;
  const read = readNumber(estimate, EPS);
  const value = read && "value" in read ? read.value : null;
  const entered = {
    reportAt: untouched ? null : at,
    estimate: value,
    basis: measure.basis === "" ? opened.eps_basis : measure.basis,
    currency: measure.currency.trim(),
  };
  const change = changesTo(opened, entered, keeps);
  const { eps_estimate: known, eps_estimate_follows_source: follows } = event;
  const lost = known !== null && follows && newMeasure(opened, entered);
  const late = locks.filter((lock) => change.report_at != null && at && at <= new Date(lock)).length;
  const moved =
    event.report_at !== opened.report_at || event.eps_estimate !== opened.eps_estimate;

  function store() {
    if (!at) {
      setProblem("This report time does not exist there. Choose another one.");
    } else if (read && "problem" in read) {
      setProblem(`Estimate: ${read.problem}`);
    } else if (Object.keys(change).length === 0) {
      setProblem("Nothing is different yet.");
    } else {
      void save(async () => {
        await changeReport(event.id, change);
        onChanged();
      });
    }
  }

  return (
    <Dialog title={`Change ${event.company.name}, ${event.period}`} busy={saving} onClose={onClose}>
      <form
        className={css.form}
        onChange={forget}
        onSubmit={(submit) => {
          submit.preventDefault();
          store();
        }}
      >
        <MomentField
          before={opened.report_at}
          value={moment}
          onChange={setMoment}
          hint={event.report_at_follows_source ? FOLLOWS : TIME_HINT}
        />
        {late > 0 && (
          <p className={css.note}>
            {late === 1
              ? "A forecast has locked after this time. With it, that forecast is not scored."
              : `${late} forecasts have locked after this time. With it, they are not scored.`}
          </p>
        )}
        <NumberField
          label="Estimate of earnings per share"
          hint={follows ? FOLLOWS : ESTIMATE_HINT}
          before={trimmed(opened.eps_estimate ?? "")}
          value={estimate}
          onChange={setEstimate}
          limits={EPS}
          show={(number) => perShare(number, measure.currency)}
        />
        {locks.length > 0 && change.eps_estimate !== undefined && (
          <p className={css.note}>
            Forecasts that have locked keep the estimate they were asked about. They are scored
            against that one.
          </p>
        )}
        <MeasureFields
          value={measure}
          onChange={setMeasure}
          hint={BASIS_HINT}
          country={event.company.country}
          fixed={used ? "Basis and currency stay, because this report has runs or results." : null}
        />
        {lost && change.eps_estimate === undefined && (
          <p className={css.note}>
            The estimate of {perShare(known, event.currency)} came from a source for the old basis
            and currency, so it goes away with this change.
          </p>
        )}
        {lost && value !== null && (keeps || change.eps_estimate === undefined) && (
          <label className={css.check}>
            <input
              type="checkbox"
              checked={keeps}
              onChange={(tick) => {
                setKeeps(tick.target.checked);
              }}
            />
            The estimate above holds for the new basis and currency as well. Keep it.
          </label>
        )}
        <p className={css.note}>
          {moved
            ? "The report has changed since this form was opened. Fields that you leave alone keep the new values. Now: "
            : "Now: "}
          {showMoment(event.report_at)},{" "}
          {known === null ? "no estimate" : perShare(known, event.currency)}.
        </p>
        <div className={css.footer}>
          {problem && (
            <p role="alert" className={css.problem}>
              {problem}
            </p>
          )}
          <div className={css.buttons}>
            <Button look="main" type="submit" idle={saving}>
              {saving ? "Saving" : "Save the change"}
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}

const FOLLOWS = "Follows the source now. Once you change it, it stays as you set it, for good.";
