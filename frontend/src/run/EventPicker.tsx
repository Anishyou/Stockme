import type { EarningsEvent, PriceQuestion, SubjectKind } from "../api/types";
import { showDate, showDay } from "../lib/dates";
import css from "./EventPicker.module.css";
import { levelOf } from "./question";

interface Props {
  events: EarningsEvent[];
  event: EarningsEvent | null;
  /** About share prices. Without any, the list holds only reports. */
  questions: PriceQuestion[];
  question: PriceQuestion | null;
  disabled: boolean;
  onChoose: (kind: SubjectKind, id: number) => void;
}

const withChosen = <T extends { id: number }>(all: T[], chosen: T | null) =>
  chosen && !all.some((one) => one.id === chosen.id) ? [chosen, ...all] : all;

/** What the agents forecast. A plain select, because it works everywhere. */
export function EventPicker({ events, event, questions, question, disabled, onChoose }: Props) {
  const reports = withChosen(events, event);
  const prices = withChosen(questions, question);
  if (reports.length + prices.length === 0) return null;
  const chosen = question ?? event;
  const ofReports = reports.map(({ id, company, period, report_at }) => (
    <option key={id} value={id}>
      {company.name}, {period}, {showDate(report_at)}
    </option>
  ));
  return (
    <select
      className={css.picker}
      aria-label={prices.length === 0 ? "Company and report" : "Report or share price"}
      value={chosen?.id ?? ""}
      disabled={disabled}
      onChange={(change) => {
        // The two kinds share their numbers, so none stands for both.
        const id = Number(change.target.value);
        onChoose(prices.some((price) => price.id === id) ? "price" : "earnings", id);
      }}
    >
      {!chosen && (
        <option value="" disabled>
          Pick a company
        </option>
      )}
      {prices.length === 0 ? (
        ofReports
      ) : (
        <>
          {reports.length > 0 && <optgroup label="Earnings reports">{ofReports}</optgroup>}
          <optgroup label="Share prices">
            {prices.map((price) => (
              <option key={price.id} value={price.id}>
                {price.company.name}, above {levelOf(price)}, {showDay(price.day)}
              </option>
            ))}
          </optgroup>
        </>
      )}
    </select>
  );
}
