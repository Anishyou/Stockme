import type { CSSProperties } from "react";
import { count } from "../lib/words";
import { MARK, type Layout } from "./judgeLayout";
import css from "./JudgeTrack.module.css";
import type { Reveal } from "./useReveal";

interface Props {
  layout: Layout;
  /** Which judges have answered. What they said stays hidden until the lock. */
  spoken: boolean[];
  median: number | null;
  /** The median in more digits, where whole percent would say too little */
  shown?: string | undefined;
  reveal: Reveal;
  ends: [string, string];
}

const join = (...looks: (string | false | undefined)[]) => looks.filter(Boolean).join(" ");

const sized = (size: number) => ({ "--size": `${size}px` }) as CSSProperties;

/**
 * One dot for each judge on a line from a sure no to a sure yes. In the end the median stands
 * on the line in cream. With an odd number of judges it is one of their dots. With an even
 * number it lies between two of them, so it gets a shape of its own. If those two are the same, one
 * of them stands for both, and the other has the outline of a middle answer.
 */
export function JudgeTrack({ layout, spoken, median, shown: exact, reveal, ends }: Props) {
  const { between } = layout;
  const big = layout.size >= MARK;
  const everybody = reveal.answered >= layout.dots.length;
  const marked = median !== null && reveal.met && everybody && between !== null;
  const marker = exact ?? median;
  return (
    <div
      role="img"
      aria-label={label(layout, spoken, reveal.done, marker)}
      className={css.track}
      style={{ height: layout.height }}
    >
      <div className={css.line} />
      {marked && (
        <div
          className={css.between}
          style={{ left: `${between[0]}%`, width: `${between[1] - between[0]}%` }}
        />
      )}
      {layout.dots.map((dot, i) => {
        const shown = dot.answer !== null && i < reveal.answered;
        const place = shown ? dot : layout.waiting[i];
        const winner = shown && dot.counts && reveal.met;
        // Two middle answers meet halfway for a moment, and then go back to where they belong.
        const meets = shown && marked && dot.middle && !reveal.drop;
        const left = meets ? median : (place?.left ?? 0);
        const up = winner || meets ? MARK / 2 : (place?.up ?? 0);
        return (
          <span
            key={i}
            className={join(css.place, winner && css.above)}
            style={{ transform: `translate(${left}%, ${-up}px)` }}
          >
            <span
              className={join(
                css.dot,
                spoken[i] && css.spoken,
                shown && css.shown,
                shown && !dot.middle && reveal.cut > dot.depth && css.out,
                shown && reveal.met && everybody && dot.middle && !winner && css.middle,
                winner && css.winner,
              )}
              style={sized(winner ? MARK : layout.size)}
            >
              {winner ? marker : shown && big ? dot.answer : ""}
            </span>
          </span>
        );
      })}
      {marked && (
        <span
          className={join(css.place, css.above)}
          style={{ transform: `translate(${median}%, ${-MARK / 2}px)` }}
        >
          <span className={join(css.dot, css.winner, css.halfway)} style={sized(MARK)}>
            {marker}
          </span>
        </span>
      )}
      {/* The number that counts falls into the result, while its dot stays. */}
      {median !== null && reveal.drop && !reveal.done && (
        <span
          className={join(css.place, css.above)}
          style={{ transform: `translate(${median}%, ${-MARK / 2}px)` }}
        >
          <span className={css.falling}>
            <span
              className={join(css.dot, css.winner, between !== null && css.halfway)}
              style={sized(MARK)}
            />
          </span>
        </span>
      )}
      <span className={join(css.end, css.low)}>{ends[0]}</span>
      <span className={join(css.end, css.half)}>50%</span>
      <span className={join(css.end, css.high)}>{ends[1]}</span>
    </div>
  );
}

function label(
  { dots, between }: Layout,
  spoken: boolean[],
  revealed: boolean,
  marker: string | number | null,
): string {
  const answers = dots.flatMap((dot) => dot.answer ?? []);
  if (revealed && answers.length > 0) {
    if (answers.length === 1) return `The judge answered ${answers.join()} percent`;
    const range = `Judges range from ${Math.min(...answers)} to ${Math.max(...answers)} percent`;
    if (marker === null) return range;
    const isPair = answers.length === 2;
    if (between) return `${range}. Halfway between the two ${isPair ? "" : "middle "}answers is ${marker} percent`;
    if (isPair) return `Both judges answered ${marker} percent`;
    return dots.filter((dot) => dot.middle).length === 2
      ? `${range}. Both middle answers are ${marker} percent`
      : `${range}. The middle answer is ${marker} percent`;
  }
  const done = spoken.filter(Boolean).length;
  return done > 0
    ? `${done} of ${count(spoken.length, "judge")} have answered. The answers stay hidden until the lock.`
    : "Waiting for the judges";
}
