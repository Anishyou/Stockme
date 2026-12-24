import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type RefCallback,
  type RefObject,
} from "react";

const REDUCED = "(prefers-reduced-motion: reduce)";

/** Whether a media query of the style sheets holds, kept up to date */
export function useMedia(query: string): boolean {
  const follow = useCallback(
    (changed: () => void) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", changed);
      return () => {
        media.removeEventListener("change", changed);
      };
    },
    [query],
  );
  return useSyncExternalStore(follow, () => window.matchMedia(query).matches);
}

export const useReducedMotion = () => useMedia(REDUCED);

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

/** The height of an element with its padding and borders, kept up to date */
export function useHeight(before: number) {
  const [height, setHeight] = useState(before);
  const ref = useCallback<RefCallback<HTMLElement>>((element) => {
    if (!element) return;
    const observer = new ResizeObserver(() => {
      if (element.offsetHeight > 0) setHeight(element.offsetHeight);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [ref, height] as const;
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

/** Tells when the visitor comes back to this page. */
export function onReturn(act: () => void): () => void {
  const back = () => {
    if (!document.hidden) act();
  };
  document.addEventListener("visibilitychange", back);
  window.addEventListener("focus", back);
  return () => {
    document.removeEventListener("visibilitychange", back);
    window.removeEventListener("focus", back);
  };
}

/** Counts how often the visitor came back to this page, for what may have changed meanwhile. */
export function useVisits(): number {
  const [visits, setVisits] = useState(0);
  useEffect(
    () =>
      onReturn(() => {
        setVisits((n) => n + 1);
      }),
    [],
  );
  return visits;
}

/**
 * Does something after a pause. While nobody sees the page it waits, so that a forgotten tab
 * does not ask the service for hours. Gives back a way to call it off.
 */
export function afterPause(ms: number, act: () => void, also?: "also hidden"): () => void {
  let stopWaiting = () => {
    // Not waiting for anybody yet
  };
  const timer = setTimeout(() => {
    if (also || !document.hidden) {
      act();
      return;
    }
    stopWaiting = onReturn(() => {
      stopWaiting();
      act();
    });
  }, ms);
  return () => {
    clearTimeout(timer);
    stopWaiting();
  };
}

const SCROLL_KEYS = ["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", " "];
const TAKES_KEYS = "input, select, textarea, button, summary";

/**
 * Whether the visitor has scrolled since the subject changed, so that the page does not pull
 * them away from what they read. Scrolling done by the page itself does not count.
 */
export function useHasScrolled(subject: unknown): RefObject<boolean> {
  const scrolled = useRef(false);
  useEffect(() => {
    scrolled.current = false;
    const note = () => {
      scrolled.current = true;
    };
    const onKey = ({ key, target }: KeyboardEvent) => {
      const taken = target instanceof Element && target.matches(TAKES_KEYS);
      // The Tab key moves the page along with the focus.
      if (key === "Tab" || (SCROLL_KEYS.includes(key) && (!taken || key.startsWith("Page")))) note();
    };
    // A press on the page itself, beside all its content, is one on the scroll bar.
    const onPress = ({ target }: Event) => {
      if (target === document.documentElement) note();
    };
    window.addEventListener("wheel", note, { passive: true });
    window.addEventListener("touchmove", note, { passive: true });
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onPress);
    return () => {
      window.removeEventListener("wheel", note);
      window.removeEventListener("touchmove", note);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onPress);
    };
  }, [subject]);
  return scrolled;
}
