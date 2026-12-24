import { useEffect, useState } from "react";
import { pairsOf } from "./judgeLayout";

/** How far the lock scene has got. */
export interface Reveal {
  /** Judges whose answer has moved to its place on the line */
  answered: number;
  /** Pairs of outer answers that have dropped out */
  cut: number;
  /** Two middle answers have met halfway */
  met: boolean;
  /** The middle answer falls into the result */
  drop: boolean;
  done: boolean;
}

export const HIDDEN: Reveal = { answered: 0, cut: 0, met: false, drop: false, done: false };
export const FINISHED: Reveal = {
  answered: Infinity,
  cut: Infinity,
  met: true,
  drop: true,
  done: true,
};

const FALL = 330;

/** The steps of the scene with the moment of each in milliseconds, as in the mockup. */
export function scene(judges: number): [number, Partial<Reveal>][] {
  const gap = Math.min(260, 1500 / judges);
  const pairs = pairsOf(judges);
  const each = Math.min(300, 1500 / Math.max(1, pairs));
  const cuts = gap * judges + 1100;
  const drop = cuts + each * pairs + 420;
  return [
    ...Array.from({ length: judges }, (_, i): [number, Partial<Reveal>] => [
      gap * (i + 1),
      { answered: i + 1 },
    ]),
    ...Array.from({ length: pairs }, (_, i): [number, Partial<Reveal>] => [
      cuts + each * (i + 1),
      { cut: i + 1 },
    ]),
    [cuts + each * pairs, { met: true }],
    [drop, { drop: true }],
    [drop + FALL, FINISHED],
  ];
}

/** If nobody looks at the judges for this long, the finished picture has to do. */
const WAIT_FOR_EYES = 4000;

/**
 * Plays the lock scene once for a run that has just locked, as soon as the judges are on
 * the screen. Somebody who does not look, or cannot, gets the finished picture.
 */
export function useReveal(run: number | null, judges: number, inView: boolean): Reveal {
  const [playing, setPlaying] = useState<number | null>(null);
  const [state, setState] = useState<{ run: number | null; at: Reveal }>({ run, at: HIDDEN });

  useEffect(() => {
    if (run === null || playing === run) return;
    const timer = setTimeout(
      () => {
        if (inView) setPlaying(run);
        else setState({ run, at: FINISHED });
      },
      inView ? 0 : WAIT_FOR_EYES,
    );
    return () => {
      clearTimeout(timer);
    };
  }, [run, playing, inView]);

  useEffect(() => {
    if (run === null || playing !== run) return;
    const timers = scene(judges).map(([moment, change]) =>
      setTimeout(() => {
        setState((before) => {
          const at = before.run === run ? before.at : HIDDEN;
          return at.done ? before : { run, at: { ...at, ...change } };
        });
      }, moment),
    );
    return () => {
      timers.forEach(clearTimeout);
    };
  }, [run, judges, playing]);

  return state.run === run ? state.at : HIDDEN;
}
