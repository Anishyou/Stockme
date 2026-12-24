import type { Horizon, SubjectKind } from "../api/types";
import { showDay } from "../lib/dates";
import { CompanyOptions } from "../prices/CompanyOptions";
import { Switch } from "../ui/Switch";
import css from "./AskRow.module.css";
import type { RunScreen } from "./useRunScreen";

const KINDS: { value: SubjectKind; name: string; asks: string }[] = [
  { value: "price", name: "Share price", asks: "will it go up?" },
  { value: "earnings", name: "Earnings", asks: "will they beat?" },
];
const SPANS: [Horizon, string][] = [
  ["week", "In a week"],
  ["month", "In a month"],
  ["quarter", "In three months"],
];

/** What the agents forecast, in one row. Choosing stores nothing and costs nothing. */
export function AskRow({ screen }: { screen: RunScreen }) {
  const { kind, company, companies, question, horizon, busy, choose } = screen;
  // A question that the address names has its own day, which no span has to be any more.
  const fixed = screen.named ? question : null;
  const known = companies ?? (company ? [company] : []);
  return (
    <div className={css.choices}>
      <Switch
        label="What to forecast"
        options={KINDS}
        current={kind}
        disabled={busy}
        onChange={(kind) => {
          choose({ kind });
        }}
      />
      <select
        className={css.company}
        aria-label="Company"
        value={company?.id ?? ""}
        disabled={busy || known.length === 0}
        onChange={(event) => {
          choose({ company: Number(event.target.value) });
        }}
      >
        {!company && (
          <option value="" disabled>
            {companies ? "Choose a company" : "Company"}
          </option>
        )}
        {kind === "price" && companies ? (
          <CompanyOptions companies={companies} />
        ) : (
          known.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))
        )}
      </select>
      {kind === "price" && (
        <select
          className={css.span}
          aria-label="How far ahead"
          value={fixed ? "" : horizon}
          disabled={busy}
          onChange={(event) => {
            const next = SPANS.find(([span]) => span === event.target.value);
            if (next) choose({ horizon: next[0] });
          }}
        >
          {fixed && (
            <option value="" disabled>
              {`On ${showDay(fixed.day)}`}
            </option>
          )}
          {SPANS.map(([span, name]) => (
            <option key={span} value={span}>
              {name}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}
