import { useEffect, useRef, useState, type RefObject } from "react";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import css from "./StartOver.module.css";
import type { RunScreen } from "./useRunScreen";

/** Throws the draft away. Documents that somebody has typed in do not go without a question. */
export function StartOver({ screen, next }: { screen: RunScreen; next: RefObject<HTMLButtonElement | null> }) {
  const [asking, setAsking] = useState(false);
  const { addedInAll: added, busy, canStartOver } = screen;
  // This button goes away with the draft, and the place of the keyboard with it.
  const went = useRef(false);
  useEffect(() => {
    if (canStartOver || !went.current) return;
    went.current = false;
    next.current?.focus();
  }, [canStartOver, next]);
  if (!canStartOver) return null;
  const go = () => {
    setAsking(false);
    went.current = true;
    screen.startOver();
  };
  return (
    <>
      <Button
        look="quiet"
        disabled={busy}
        onClick={() => {
          if (added > 0) setAsking(true);
          else go();
        }}
      >
        Start over
      </Button>
      {asking && (
        <Dialog
          title="Start over?"
          onClose={() => {
            setAsking(false);
          }}
        >
          <div className={css.ask}>
            <p>
              This removes the {added === 1 ? "document" : count(added, "document")} that you added by hand, and the page goes back to
              the usual team and no question. Runs and forecasts stay.
            </p>
            <div>
              <Button look="main" onClick={go}>
                {added === 1 ? "Remove it and start over" : "Remove them and start over"}
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
