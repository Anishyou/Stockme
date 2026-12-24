import { cx } from "../cx";
import { useBeats } from "../motion";
import { BEAT, during, Preview } from "./Preview";
import css from "./Preview.module.css";

/** Each sentence with the part that changed in the middle */
const PAIRS = [
  {
    before: ["We expect revenue to grow by ", "at least 8%", "."],
    after: ["We expect revenue to grow ", "in the high single digits", "."],
    tag: "Softer outlook, sent to the bear",
  },
  {
    before: ["", "We plan to complete the buyback this year.", ""],
    after: ["", "The buyback is not mentioned.", ""],
    tag: "Dropped promise, sent to the bear",
  },
] as const;

export function Changes() {
  const [ref, beat] = useBeats(BEAT, 5);
  const t = beat % 8;
  const { before, after, tag } = PAIRS[Math.floor(beat / 8) % 2 ? 1 : 0];
  const on = (from: number) => during(t, from, 7) && css.on;
  return (
    <Preview
      area={ref}
      shows="An old sentence is struck out, and what is new in its successor is marked."
    >
      <div className={css.changes}>
        <p className={css.before}>
          {before[0]}
          <span className={cx(css.cut, on(1))}>{before[1]}</span>
          {before[2]}
        </p>
        <p className={cx(css.after, on(2))}>
          {after[0]}
          <span className={cx(css.mark, on(3))}>{after[1]}</span>
          {after[2]}
        </p>
        <span className={cx(css.tag, on(4))}>{tag}</span>
      </div>
    </Preview>
  );
}
