import { useEffect, useEffectEvent, useRef } from "react";
import css from "./Landscape.module.css";
import { coloursOf, MOST_DENSE, paint, type Colours } from "./paint";
import { paceKeeper } from "./pace";
import { picture } from "./picture";
import type { Story } from "./story";
import type { View } from "./view";

/** Seconds between two pictures while the lines only drift. More of them would only cost power. */
const CALM = 1 / 32;

/** Whether this browser draws on a canvas at all */
export function canDraw(): boolean {
  try {
    return Boolean(document.createElement("canvas").getContext("2d"));
  } catch {
    return false;
  }
}

interface Props {
  view: View;
  /** Where the story stands. It goes on only while this is running. */
  story: Story;
  running: boolean;
  /** After each picture */
  onFrame?: () => void;
  /** Drawing is too slow here, or does not work. */
  onFail: () => void;
}

/** The lines on a canvas. It draws only while it is running, and once whenever its size changes. */
export default function Landscape({ view, story, running, onFrame, onFail }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const most = useRef(MOST_DENSE);
  // The page is always light, so once is enough.
  const colours = useRef<Colours>(null);

  const attempt = () => {
    const element = canvas.current;
    const pen = element?.getContext("2d");
    if (!element || !pen) {
      onFail();
      return;
    }
    const density = Math.min(window.devicePixelRatio || 1, most.current);
    const [width, height] = [Math.round(view.width * density), Math.round(view.height * density)];
    if (element.width !== width || element.height !== height) {
      element.width = width;
      element.height = height;
    }
    colours.current ??= coloursOf(element);
    paint(pen, picture(story, view), view, colours.current, density);
  };
  // A canvas can give up in the middle, for example without memory. The page then goes on without.
  const draw = useEffectEvent(() => {
    try {
      attempt();
    } catch {
      onFail();
    }
  });
  const step = useEffectEvent((seconds: number) => {
    story.advance(seconds);
    draw();
    onFrame?.();
  });
  const slow = useEffectEvent((answer: "too slow" | "coarser" | "fine") => {
    if (answer === "coarser") most.current = 1;
    if (answer === "too slow") onFail();
  });

  useEffect(() => {
    draw();
  }, [view, story]);

  useEffect(() => {
    if (!running) return;
    const pace = paceKeeper();
    let last: number | null = null;
    let waited = 0;
    let frame = requestAnimationFrame(function next(now) {
      const seconds = last === null ? 0 : (now - last) / 1000;
      slow(pace(seconds, last !== null));
      last = now;
      // After a hiccup the picture goes on where it was, and does not jump.
      waited += Math.min(seconds, 0.05);
      if (story.busy || waited >= CALM) {
        step(waited);
        waited = 0;
      }
      frame = requestAnimationFrame(next);
    });
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [running, story]);

  return <canvas ref={canvas} className={css.landscape} aria-hidden="true" />;
}
