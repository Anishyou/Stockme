import { changeReport } from "../api/reports";
import type { ReportDetail } from "../api/types";
import { showDay, showMoment, showWhen } from "../lib/dates";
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
  onDecided: () => void;
}

/**
 * The calendar source names a time before ours. Nobody but the owner can say which is right, and
 * once they did, the page says whether they could know the result by then.
 */
export function EarlierReport({ event, onCorrect, onDecided }: Props) {
  const { saving, problem, save } = useSave();
  const { earlier_report: earlier, time_decision: decision } = event;
  const decide = (time: string | null) =>
    void save(async () => {
      await changeReport(event.id, { refused_source_time: time });
      onDecided();
    });
  const refused = decision?.refused_source_time;
  return (
    <>
      {decision && (refused || decision.result_was_known) && (
        <div className={css.next}>
          <p>
            {refused
              ? `The source named an earlier report time, ${showMoment(refused)}. You kept the one here ${showWhen(decision.decided_at)}.`
              : earlier
                ? `You last decided about the report time ${showWhen(decision.decided_at)}, and now it is open again.`
                : `The source named an earlier report time. You changed the one here ${showWhen(decision.decided_at)}.`}
            {decision.result_was_known && (
              <strong> A result was already known then, so this choice was not blind.</strong>
            )}
          </p>
          {refused && (
            <Button
              idle={saving}
              onClick={() => {
                decide(null);
              }}
            >
              Take this back
            </Button>
          )}
        </div>
      )}
      {earlier && (
        <div className={css.next}>
          <p className={css.state}>The report may have come earlier than it says here.</p>
          <p>
            {earlier.seen_at
              ? `The source of the earnings dates already had the reported figure on ${showMoment(earlier.seen_at)}, for a report of`
              : "The source of the earnings dates now says"}{" "}
            {showDay(earlier.report_date)}
            {earlier.hour && PARTS[earlier.hour]}. That is {showMoment(earlier.report_at)} at the
            earliest. Here it is {showMoment(event.report_at)}. A forecast that locked in between is not
            scored until you decide.
          </p>
          <div className={css.choices}>
            <Button onClick={onCorrect}>Correct the time</Button>
            <Button
              idle={saving}
              onClick={() => {
                decide(earlier.report_at);
              }}
            >
              Keep the time here
            </Button>
          </div>
        </div>
      )}
      {problem && <p role="alert">{problem}</p>}
    </>
  );
}
