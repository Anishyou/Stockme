import type { CSSProperties } from "react";
import { cx } from "./cx";
import css from "./ErrorBar.module.css";
import type { Call } from "./samples";

/** Values for the styles, such as places in percent */
export const vars = (values: Record<`--${string}`, string | number>) => values as CSSProperties;

/** The dot is what we said, the ring what happened, and the bar between them our error. */
export function ErrorBar({ call, said, known }: { call: Call; said: boolean; known: boolean }) {
  const { chance, beat } = call;
  const end = beat ? 100 : 0;
  return (
    <div
      className={cx(css.error, said && css.said, known && css.known)}
      style={vars({
        "--chance": `${chance}%`,
        "--end": `${end}%`,
        "--left": `${Math.min(chance, end)}%`,
        "--width": `${Math.abs(end - chance)}%`,
        "--origin": beat ? "left" : "right",
      })}
    >
      <span className={css.axis} />
      <span className={cx(css.gap, chance >= 50 !== beat && css.wrong)} />
      <span className={css.ring} />
      <span className={css.dot}>{chance}%</span>
    </div>
  );
}
