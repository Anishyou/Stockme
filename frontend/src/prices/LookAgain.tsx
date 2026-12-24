import { useState } from "react";
import { lookAgain } from "../api/prices";
import type { PriceQuestion, Recheck } from "../api/types";
import { showDay } from "../lib/dates";
import form from "../reports/Form.module.css";
import { useSave } from "../reports/useSave";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";

const OUTCOMES: Record<Recheck["outcome"], (day: string) => string> = {
  new: () => "The closing price is recorded. The page shows it now.",
  same: () => "Nothing has changed: the stored closing price is the one that is recorded already.",
  no_close: (day) =>
    `No closing price of ${day} is stored yet. If the exchange did not trade that day, there will never be one.`,
  splits_unknown: () =>
    "There is a closing price, but it is not clear yet whether the shares were split. It is looked at again with the next one.",
};

/** Reads the stored close once more. The only thing to type is why. */
export function LookAgain({
  question,
  hasResult,
  onDone,
  onClose,
}: {
  question: PriceQuestion;
  hasResult: boolean;
  onDone: () => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  /** What came of it, in words */
  const [outcome, setOutcome] = useState<string | null>(null);
  const { saving, problem, forget, save } = useSave();
  const day = showDay(question.day);

  function look() {
    void save(async () => {
      const answer = await lookAgain(question.id, reason.trim());
      // Only the service knows more about shares that may have been split.
      setOutcome(answer.note ?? OUTCOMES[answer.outcome](day));
      onDone();
    });
  }

  return (
    <Dialog title="Look again" busy={saving} onClose={onClose}>
      <form
        className={form.form}
        onChange={forget}
        onSubmit={(event) => {
          event.preventDefault();
          look();
        }}
      >
        <p className={form.lead}>
          This reads the closing price of {day} once more, as it is stored here. No price can be typed
          in: if the source is wrong, it has to be corrected there.
          {hasResult && " A new figure becomes a correction, and the old one stays in the history."}
        </p>
        <Field
          label="Why look again?"
          hint={hasResult ? "Kept with the correction, if there is one" : "Such as: prices were collected just now"}
        >
          {(field) => (
            <textarea
              {...field}
              className={`${field.className} ${form.short ?? ""}`}
              required
              maxLength={1000}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                setOutcome(null);
              }}
            />
          )}
        </Field>
        <div role="status">{outcome && <p className={form.note}>{outcome}</p>}</div>
        {problem && (
          <p role="alert" className={form.problem}>
            {problem}
          </p>
        )}
        <div className={form.buttons}>
          <Button look="main" type="submit" idle={saving || reason.trim() === ""}>
            {saving ? "Looking" : "Look again"}
          </Button>
          {outcome && <Button onClick={onClose}>Close</Button>}
        </div>
      </form>
    </Dialog>
  );
}
