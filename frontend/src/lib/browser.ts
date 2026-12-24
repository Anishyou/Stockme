import {
  useCallback,
  useEffect,
  useEffectEvent,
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

/** The part of the window that an on-screen keyboard leaves free */
function freeHeight(): number {
  const view = window.visualViewport;
  return view ? view.offsetTop + view.height : window.innerHeight;
}

/** In milliseconds */
const SETTLED = 80;

/**
 * Keeps the end of something in sight after the visitor has done something there, also when what
 * stands above it grows later. It begins anew with each value of `since` but the first, and ends
 * as soon as the visitor scrolls or presses something else. `from` is the first part that has to
 * be seen with it. Null for nothing to keep.
 */
export function useStaysInSight(
  whole: RefObject<HTMLElement | null>,
  from: () => Element | null | undefined,
  since: number | null,
) {
  const first = useRef(since);
  const scrolled = useHasScrolled(since);
  const reduced = useReducedMotion();
  const look = useEffectEvent(() => {
    const element = whole.current;
    if (!element || scrolled.current) return;
    const top = (from() ?? element).getBoundingClientRect().top;
    const { bottom } = element.getBoundingClientRect();
    if (top >= 0 && bottom <= freeHeight()) return;
    element.scrollIntoView({ block: "end", behavior: reduced ? "auto" : "smooth" });
  });
  useEffect(() => {
    if (since === null || since === first.current) return;
    const leave = ({ target }: Event) => {
      if (target instanceof Node && !whole.current?.contains(target)) scrolled.current = true;
    };
    // Once the page has stopped growing, so that it moves in one go.
    let timer: ReturnType<typeof setTimeout> | undefined;
    const observer = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(look, SETTLED);
    });
    observer.observe(document.body);
    window.addEventListener("pointerdown", leave);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
      window.removeEventListener("pointerdown", leave);
    };
  }, [since, whole, scrolled]);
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
