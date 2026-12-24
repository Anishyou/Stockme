import type { CSSProperties, ReactNode } from "react";
import type { Look } from "./Mark";
import { place, type Difference } from "./scale";
import css from "./Track.module.css";

/**
 * A difference as a dot and its 95% range as a line, on a scale with zero in the middle.
 * Without a range the dot is faint, because it says next to nothing.
 */
export function Track({
  mean,
  interval,
  limit,
  look,
}: Difference & {
  limit: number;
  /** Without one it is not about a single version but about two. */
  look?: Look;
}) {
  const at = place(mean, limit);
  const low = interval ? place(interval.low, limit) : at;
  const high = interval ? place(interval.high, limit) : at;
  const style = {
    "--at": `${at}%`,
    "--low": `${low}%`,
    "--width": `${high - low}%`,
    // The range grows out of the dot, since it says how far off the dot may be.
    "--from": `${high > low ? ((at - low) / (high - low)) * 100 : 50}%`,
  } as CSSProperties;
  return (
    <span
      aria-hidden="true"
      className={`${css.track ?? ""} ${look ? (css[look] ?? "") : (css.both ?? "")} ${interval ? "" : (css.faint ?? "")}`}
      style={style}
    >
      {interval && <span className={css.range} />}
      {interval && interval.low < -limit && <span className={`${css.on ?? ""} ${css.left ?? ""}`} />}
      {interval && interval.high > limit && <span className={`${css.on ?? ""} ${css.right ?? ""}`} />}
      <span className={css.dot} />
    </span>
  );
}

/** What the scale means, below it. Both ends say who is better there. */
export function Scale({ left, middle, right }: {
  left: ReactNode;
  middle: string;
  right: ReactNode;
}) {
  return (
    <span aria-hidden="true" className={css.scale}>
      <span>{left}</span>
      <span>{middle}</span>
      <span>{right}</span>
    </span>
  );
}
