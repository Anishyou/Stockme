import { useEffect, useRef, useState } from "react";
import { setBudget } from "../api/budget";
import { messageOf } from "../api/request";
import type { Budget } from "../api/types";
import { showDate } from "../lib/dates";
import { usd } from "../lib/decimal";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Short } from "../ui/Short";
import css from "./MonthlyBudget.module.css";

/** The same words wherever it is asked for */
export const SET_BUDGET = "Set a monthly budget";

/** What models may cost in a month. Left out if this server has no such limit. */
export function MonthlyBudget({
  budget,
  besideRun,
  open,
  onOpen,
  onClose,
  onChange,
}: {
  budget: Budget | null;
  /** What a run has spent stands next to it, so it has to say what it is about itself. */
  besideRun: boolean;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  onChange: () => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const saved = useRef(false);
  const limit = budget?.limit_usd;
  // The button that opened the form can be gone with the reason for it. Then this one goes on.
  useEffect(() => {
    if (!saved.current) return;
    saved.current = false;
    if (document.activeElement === document.body) button.current?.focus();
  }, [limit]);
  if (!budget) return null;
  return (
    <>
      <Button ref={button} look="quiet" onClick={onOpen}>
        {budget.limit_usd === null ? (
          besideRun ? (
            "Monthly budget: not set"
          ) : (
            SET_BUDGET
          )
        ) : (
          <Short of="month" amounts={[usd(budget.spent_usd), usd(budget.limit_usd)]}>
            {`This month ${usd(budget.spent_usd)} of ${usd(budget.limit_usd)}`}
          </Short>
        )}
      </Button>
      {open && (
        <BudgetDialog
          budget={budget}
          onSaved={() => {
            saved.current = true;
            onChange();
          }}
          onClose={onClose}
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
            : "A run or a look back starts only if all that it may cost still fits. Open ones go on."}
        </p>
        <Field
          label="Most the models may cost per month, in US dollars"
          hint="Type an amount such as 20 or 12.50, without a sign. 0 stops all new paid runs and look backs. Free fake agents can still run."
        >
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
          <Fact name="Open runs and look backs may still spend" value={usd(budget.open_runs_usd)} />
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
