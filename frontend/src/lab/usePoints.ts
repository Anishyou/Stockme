import { useState, type KeyboardEvent } from "react";

const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };

/**
 * Makes the marks of a chart one stop for the Tab key. The arrow keys go from mark to mark,
 * Home and End to the first and last, and Escape puts the note away. The marks have to stand
 * inside an element with `data-points`.
 */
export function usePoints(count: number) {
  const [chosen, setChosen] = useState(0);
  const current = Math.min(chosen, count - 1);
  return (index: number) => ({
    type: "button" as const,
    "data-point": "",
    tabIndex: index === current ? 0 : -1,
    onFocus: () => {
      setChosen(index);
    },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      const { key, currentTarget } = event;
      if (key === "Escape") {
        currentTarget.blur();
        return;
      }
      const step = STEPS[key];
      const next =
        key === "Home" ? 0 : key === "End" ? count - 1 : step === undefined ? null : index + step;
      if (next === null) return;
      event.preventDefault();
      const marks = currentTarget
        .closest("[data-points]")
        ?.querySelectorAll<HTMLElement>("[data-point]");
      marks?.[Math.min(count - 1, Math.max(0, next))]?.focus();
    },
  });
}
