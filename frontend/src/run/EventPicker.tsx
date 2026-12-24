import type { EarningsEvent } from "../api/types";
import { showDate } from "../lib/dates";
import css from "./EventPicker.module.css";

/** Which report the agents forecast. A plain select, because it works everywhere. */
export function EventPicker({
  events,
  event,
  disabled,
  onChoose,
}: {
  events: EarningsEvent[];
  event: EarningsEvent | null;
  disabled: boolean;
  onChoose: (id: number) => void;
}) {
  const options = event && !events.some((e) => e.id === event.id) ? [event, ...events] : events;
  if (options.length === 0) return null;
  return (
    <select
      className={css.picker}
      aria-label="Company and report"
      value={event?.id ?? ""}
      disabled={disabled}
      onChange={(change) => {
        onChoose(Number(change.target.value));
      }}
    >
      {!event && (
        <option value="" disabled>
          Pick a company
        </option>
      )}
      {options.map(({ id, company, period, report_at }) => (
        <option key={id} value={id}>
          {company.name}, {period}, {showDate(report_at)}
        </option>
      ))}
    </select>
  );
}
