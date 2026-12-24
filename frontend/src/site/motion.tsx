import {
  createContext,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
  type RefCallback,
} from "react";
import { useInView, useReducedMotion } from "../lib/browser";
import buttons from "./Buttons.module.css";
import { Icon } from "./Icons";

interface Motion {
  paused: boolean;
  setPaused: (paused: boolean) => void;
  /** The visitor prefers reduced motion, so everything shows its finished picture. */
  still: boolean;
}

const MotionContext = createContext<Motion>({
  paused: false,
  setPaused: () => undefined,
  still: false,
});

/** Around a public page: one switch for everything that moves on it. */
export function MotionSwitch({ children }: { children: ReactNode }) {
  const [paused, setPaused] = useState(false);
  const still = useReducedMotion();
  return <MotionContext value={{ paused, setPaused, still }}>{children}</MotionContext>;
}

export const useMotion = () => useContext(MotionContext);

function onTabChange(changed: () => void) {
  document.addEventListener("visibilitychange", changed);
  return () => {
    document.removeEventListener("visibilitychange", changed);
  };
}

/**
 * Whether something may move now: this share of it can be seen, its tab is in front, and
 * nobody has paused the page or prefers no motion.
 */
export function useRunning(share: number): [RefCallback<HTMLElement>, boolean] {
  const { paused, still } = useMotion();
  const [ref, inView] = useInView(share);
  const inFront = useSyncExternalStore(onTabChange, () => !document.hidden);
  return [ref, inView && inFront && !paused && !still];
}

/**
 * Counts the beats of a loop while it may move. A still page stands at the beat `finished`, and
 * so does a loop that is `held`.
 */
export function useBeats(
  ms: number,
  finished: number,
  share = 0.35,
  held = false,
): [RefCallback<HTMLElement>, number] {
  const { still } = useMotion();
  const [ref, running] = useRunning(share);
  const [beat, setBeat] = useState(0);
  useEffect(() => {
    if (!running || held) return;
    const timer = setInterval(() => {
      setBeat((n) => n + 1);
    }, ms);
    return () => {
      clearInterval(timer);
    };
  }, [running, held, ms]);
  return [ref, still || held ? finished : beat];
}

/**
 * Stops and starts everything on the page. Without motion there is nothing to stop, so then it is
 * not there. If it has the focus at that moment, it stays until the focus has moved on.
 */
export function PauseButton() {
  const { paused, setPaused, still } = useMotion();
  const [held, setHeld] = useState(false);
  if (still && !held) return null;
  const label = still ? "Motion is off" : paused ? "Play motion" : "Pause motion";
  return (
    <button
      type="button"
      className={buttons.icon}
      aria-label={label}
      aria-disabled={still}
      title={label}
      onFocus={() => {
        setHeld(true);
      }}
      onBlur={() => {
        setHeld(false);
      }}
      onClick={() => {
        if (!still) setPaused(!paused);
      }}
    >
      <Icon name={paused || still ? "play" : "pause"} />
    </button>
  );
}
