import { useCallback, useState, type RefCallback } from "react";
import { viewFor, type Room, type View } from "./view";

/** In a browser that does not tell, such as the one of the tests */
const USUAL: Room = { width: 1412, height: 822, rim: 86, below: 480, beside: 740, bar: 726 };

/** Where the longest line of the words ends. Their box is wider, because it has to break them. */
function endOf(words: HTMLElement): number {
  const range = document.createRange();
  const ends = [...words.children].map((part) => {
    range.selectNodeContents(part);
    return range.getBoundingClientRect().right;
  });
  return Math.round(Math.max(...ends) - words.getBoundingClientRect().left);
}

function measure(panel: HTMLElement): Room {
  const words = panel.querySelector<HTMLElement>("[data-part=words]");
  const bar = panel.querySelector<HTMLElement>("[data-part=bar]");
  const { offsetWidth: width, offsetHeight: height } = panel;
  if (!width || !height || !words) return USUAL;
  return {
    width,
    height,
    rim: words.offsetLeft,
    below: words.offsetTop + words.offsetHeight,
    beside: words.offsetLeft + endOf(words),
    bar: bar ? bar.offsetTop : height,
  };
}

/**
 * Where the picture may draw in a blue panel, kept up to date. The parts with the names "words"
 * and "bar" in `data-part` stay free of it.
 */
export function useRoom(asks: boolean): [RefCallback<HTMLElement>, View | null] {
  const [view, setView] = useState<View | null>(null);
  const ref = useCallback<RefCallback<HTMLElement>>(
    (panel) => {
      if (!panel) return;
      let last = "";
      const observer = new ResizeObserver(() => {
        const room = measure(panel);
        const now = JSON.stringify(room);
        if (now === last) return;
        last = now;
        setView(viewFor(room, asks));
      });
      for (const part of [panel, ...panel.querySelectorAll("[data-part]")]) observer.observe(part);
      return () => {
        observer.disconnect();
      };
    },
    [asks],
  );
  return [ref, view];
}

/** One ref for two hooks that watch the same element */
export const both =
  (first: RefCallback<HTMLElement>, second: RefCallback<HTMLElement>): RefCallback<HTMLElement> =>
  (element) => {
    const ends = [first(element), second(element)];
    return () => {
      for (const end of ends) if (typeof end === "function") end();
    };
  };
