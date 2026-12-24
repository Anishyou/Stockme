import type { Forecast } from "../api/types";
import { useWidth } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { dotText, percent } from "../lib/decimal";
import { count } from "../lib/words";
import { layOut, whatCounts } from "../run/judgeLayout";
import { JudgeTrack } from "../run/JudgeTrack";
import { ENDS } from "../run/question";
import { FINISHED } from "../run/useReveal";
import css from "./Scale.module.css";

/** The track keeps this much room at its sides for half a dot. */
const MARGINS = 36;

/** What every judge answered, and when it was locked. */
export function Scale({ forecast }: { forecast: Forecast }) {
  const [ref, width] = useWidth(380);
  const answers = forecast.votes.map((vote) => percent(vote.probability));
  const judges = answers.length;
  const median = percent(forecast.median);
  const layout = layOut(answers, Math.max(200, width - MARGINS), median, true);
  const counts = whatCounts(judges, layout.between !== null);
  return (
    <div ref={ref} className={css.scale}>
      <JudgeTrack
        layout={layout}
        spoken={answers.map(() => true)}
        median={median}
        shown={dotText(forecast.median)}
        reveal={FINISHED}
        ends={ENDS[forecast.question]}
      />
      <p className={css.about}>
        {judges === 1 ? "A single judge" : `${count(judges, "judge")}. ${counts}`}. Locked {showWhen(forecast.locked_at)}.
      </p>
    </div>
  );
}
