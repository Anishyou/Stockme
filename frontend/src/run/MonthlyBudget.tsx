import { useState } from "react";
import { setBudget } from "../api/budget";
import { messageOf } from "../api/request";
import type { Budget } from "../api/types";
import { showDate } from "../lib/dates";
import { usd } from "../lib/decimal";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import css from "./MonthlyBudget.module.css";

/** What models may cost in a month. Left out if this server has no such limit. */
export function MonthlyBudget({
  budget,
  onChange,
}: {
  budget: Budget | null;
  onChange: () => void;
}) {
  const [open, setOpen] = useState(false);
  if (!budget) return null;
  return (
    <>
      <Button
        look="quiet"
        onClick={() => {
          setOpen(true);
        }}
      >
        {budget.limit_usd === null
          ? "Set a monthly budget"
          : `This month ${usd(budget.spent_usd)} of ${usd(budget.limit_usd)}`}
      </Button>
      {open && (
        <BudgetDialog
          budget={budget}
          onSaved={onChange}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}

function BudgetDialog({
  budget,
  onSaved,
  onClose,
}: {
  budget: Budget;
  onSaved: () => void;
  onClose: () => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(limit: string) {
    setSaving(true);
    try {
      await setBudget(limit);
      onSaved();
      onClose();
    } catch (error) {
      setProblem(messageOf(error));
      setSaving(false);
    }
  }

  return (
    <Dialog title="Monthly budget" onClose={onClose}>
      <form
        className={css.form}
        onSubmit={(event) => {
          event.preventDefault();
          const limit = new FormData(event.currentTarget).get("limit");
          if (typeof limit === "string") void save(limit.trim().replace(",", "."));
        }}
      >
        <p className={css.lead}>
          {budget.limit_usd === null
            ? "Until you set one, only free fake agents can run."
            : "A run starts only if its whole budget still fits. Open runs go on."}
        </p>
        <Field label="Models may cost, in US dollars a month" hint="0 allows free fake agents only">
          {(field) => (
            <input
              {...field}
              name="limit"
              required
              inputMode="decimal"
              autoComplete="off"
              pattern="\s*[0-9]{1,8}([.,][0-9]{1,2})?\s*"
              title="An amount such as 20 or 12.50"
              defaultValue={budget.limit_usd ?? ""}
            />
          )}
        </Field>
        <dl className={css.facts}>
          <Fact name="Spent this month" value={usd(budget.spent_usd)} />
          <Fact name="Open runs may still spend" value={usd(budget.open_runs_usd)} />
          {budget.limit_usd !== null && <Fact name="Left" value={usd(budget.left_usd)} />}
          <Fact name="A new month starts" value={showDate(budget.month_ends_at)} />
        </dl>
        {problem && <p role="alert">{problem}</p>}
        <div>
          <Button look="main" type="submit" disabled={saving}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}
