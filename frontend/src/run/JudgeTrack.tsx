import type { CSSProperties } from "react";
import { count } from "../lib/words";
import type { Layout } from "./judgeLayout";
import css from "./JudgeTrack.module.css";
import type { Reveal } from "./useReveal";

/** From the line to the top of the result below it */
const FALL = 86;

interface Props {
  layout: Layout;
  /** Which judges have answered. What they said stays hidden until the lock. */
  spoken: boolean[];
  median: number | null;
  reveal: Reveal;
  ends: [string, string];
}

/** One dot for each judge on a line from a sure no to a sure yes. */
export function JudgeTrack({ layout, spoken, median, reveal, ends }: Props) {
  return (
    <div
      role="img"
      aria-label={label(layout, spoken, reveal.done)}
      className={css.track}
      style={{ height: layout.height }}
    >
      <div className={css.line} />
      {layout.dots.map((dot, i) => {
        const shown = dot.answer !== null && i < reveal.answered;
        const out = shown && !dot.middle && reveal.cut > dot.depth;
        const winner = shown && dot.middle && reveal.met;
        const falling = winner && reveal.drop;
        const place = shown ? dot : layout.waiting[i];
        const left = winner && median !== null ? median : (place?.left ?? 0);
        const looks = [
          css.dot,
          spoken[i] && css.spoken,
          shown && css.shown,
          out && css.out,
          winner && css.winner,
        ];
        return (
          <span
            key={i}
            className={`${css.place ?? ""} ${falling ? (css.falling ?? "") : ""} ${out ? (css.faint ?? "") : ""}`}
            style={{
              transform: `translate(${left}%, ${falling ? FALL : -(place?.up ?? 0)}px)`,
            }}
          >
            <span
              className={looks.filter(Boolean).join(" ")}
              style={{ "--size": `${layout.size}px` } as CSSProperties}
            >
              {shown && layout.size >= 36 ? dot.answer : ""}
            </span>
          </span>
        );
      })}
      <span className={`${css.end ?? ""} ${css.low ?? ""}`}>{ends[0]}</span>
      <span className={`${css.end ?? ""} ${css.half ?? ""}`}>50%</span>
      <span className={`${css.end ?? ""} ${css.high ?? ""}`}>{ends[1]}</span>
    </div>
  );
}

function label({ dots }: Layout, spoken: boolean[], revealed: boolean): string {
  const answers = dots.flatMap((dot) => dot.answer ?? []);
  if (revealed && answers.length > 0) {
    return answers.length === 1
      ? `The judge answered ${answers.join()} percent`
      : `Judges range from ${Math.min(...answers)} to ${Math.max(...answers)} percent`;
  }
  const done = spoken.filter(Boolean).length;
  return done > 0
    ? `${done} of ${count(spoken.length, "judge")} have answered. The answers stay hidden until the lock.`
    : "Waiting for the judges";
}
