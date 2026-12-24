import { useCallback, useEffect, useState, useSyncExternalStore, type RefCallback } from "react";

const REDUCED = "(prefers-reduced-motion: reduce)";

function onMotionChange(changed: () => void) {
  const query = window.matchMedia(REDUCED);
  query.addEventListener("change", changed);
  return () => {
    query.removeEventListener("change", changed);
  };
}

export function useReducedMotion(): boolean {
  return useSyncExternalStore(onMotionChange, () => window.matchMedia(REDUCED).matches);
}

/** The width of an element, kept up to date. Put the first value on the element as its ref. */
export function useWidth(before = 960) {
  const [width, setWidth] = useState(before);
  const ref = useCallback<RefCallback<HTMLElement>>((element) => {
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      const measured = Math.round(entry?.contentRect.width ?? 0);
      if (measured > 0) setWidth(measured);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [ref, width] as const;
}

/** Whether at least this share of an element can be seen, so that motion runs only then. */
export function useInView(share: number) {
  const [inView, setInView] = useState(false);
  const ref = useCallback<RefCallback<HTMLElement>>((element) => {
    if (!element) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        setInView(entry?.isIntersecting ?? false);
      },
      { threshold: share },
    );
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, [share]);
  return [ref, inView] as const;
}

/** Counts how often the visitor came back to this page, for what may have changed meanwhile. */
export function useVisits(): number {
  const [visits, setVisits] = useState(0);
  useEffect(() => {
    const back = () => {
      if (!document.hidden) setVisits((n) => n + 1);
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => {
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("focus", back);
    };
  }, []);
  return visits;
}
