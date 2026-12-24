import type { Forecast } from "../api/types";
import { useWidth } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { chanceText, percent } from "../lib/decimal";
import { count } from "../lib/words";
import { layOut } from "../run/judgeLayout";
import { JudgeTrack } from "../run/JudgeTrack";
import { FINISHED, type Reveal } from "../run/useReveal";
import css from "./Scale.module.css";

/** The end of the lock scene, but the middle answer stays on the line instead of falling. */
const LOCKED: Reveal = { ...FINISHED, drop: false };
/** The track keeps this much room at its sides for half a dot. */
const MARGINS = 36;

/** What every judge answered, and when it was locked. */
export function Scale({ forecast }: { forecast: Forecast }) {
  const [ref, width] = useWidth(380);
  const answers = forecast.votes.map((vote) => percent(vote.probability));
  const judges = answers.length;
  const layout = layOut(answers, Math.max(200, width - MARGINS));
  return (
    <div ref={ref} className={css.scale}>
      <JudgeTrack
        // Everybody has answered, so the row above for those who wait is not needed.
        layout={{ ...layout, height: layout.height - layout.size - 12 }}
        spoken={answers.map(() => true)}
        median={percent(forecast.median)}
        // More digits than this do not fit into the dot. The sphere has them all.
        shown={chanceText(forecast.median).slice(0, 4).replace("%", "")}
        reveal={LOCKED}
        ends={
          forecast.question === "eps_beat"
            ? ["Sure miss", "Sure beat"]
            : ["Sure to trail", "Sure to lead"]
        }
      />
      <p className={css.about}>
        {judges === 1 ? "A single judge" : `${count(judges, "judge")}, the middle answer counts`}.
        Locked {showWhen(forecast.locked_at)}.
      </p>
    </div>
  );
}
