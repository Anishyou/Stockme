import { changeReport } from "../api/reports";
import type { ReportDetail } from "../api/types";
import { showDay, showMoment } from "../lib/dates";
import { Button } from "../ui/Button";
import css from "./ReportPage.module.css";
import { useSave } from "./useSave";

const PARTS = {
  bmo: ", before the market opened",
  dmh: ", while the market was open",
  amc: ", after the market closed",
};

interface Props {
  event: ReportDetail;
  onCorrect: () => void;
  onKept: () => void;
}

/** The calendar source names a time before ours. Nobody but the owner can say which is right. */
export function EarlierReport({ event, onCorrect, onKept }: Props) {
  const { saving, problem, save } = useSave();
  const earlier = event.earlier_report;
  if (!earlier) return null;
  // Berlin's exchange has no such hours in the calendar, see spec 012.
  const part = event.company.country === "US" && earlier.hour ? PARTS[earlier.hour] : "";
  return (
    <div className={css.next}>
      <p className={css.state}>The report may have come earlier than it says here.</p>
      <p>
        The source of the earnings dates now says {showDay(earlier.report_date)}
        {part}. That is {showMoment(earlier.report_at)} at the earliest. Here it is{" "}
        {showMoment(event.report_at)}. A forecast that locked in between is not scored until you
        decide.
      </p>
      <div className={css.choices}>
        <Button onClick={onCorrect}>Correct the time</Button>
        <Button
          idle={saving}
          onClick={() =>
            void save(async () => {
              await changeReport(event.id, { refused_source_time: earlier.report_at });
              onKept();
            })
          }
        >
          Keep the time here
        </Button>
      </div>
      {problem && <p role="alert">{problem}</p>}
    </div>
  );
}
