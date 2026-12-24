import { useRef, useState } from "react";
import { useMedia, useStaysInSight } from "../lib/browser";
import css from "./Chat.module.css";

export interface Message {
  id: string;
  from: "me" | "app" | "problem";
  text: string;
}

interface Props {
  messages: Message[];
  /** A run is on, so the lineup cannot change */
  locked: boolean;
  /** Something is on its way, so a message has to wait. What was typed stays. */
  waiting: string | null;
  /** What to try, while there is nothing else to say */
  tip: string;
  onSend: (text: string) => void;
}

/** So narrow a window has the chat below the page, as in the style sheets. */
const NARROW = "(max-width: 900px)";

/** The second way to set up a run. The first are the choices beside the start button. */
export function Chat({
  messages,
  locked,
  waiting,
  tip,
  onSend,
}: Props) {
  const [text, setText] = useState("");
  const [sent, setSent] = useState(0);
  const whole = useRef<HTMLElement>(null);
  const log = useRef<HTMLDivElement>(null);
  // Below the page, an answer that changes the page would push itself off the screen.
  const isBelow = useMedia(NARROW);
  useStaysInSight(whole, () => log.current?.lastElementChild, isBelow ? sent : null);

  return (
    <aside ref={whole} className={css.chat}>
      <div className={css.scroll}>
        <div className={css.talk}>
          <h2>Set up by typing</h2>
          <div className={css.messages} role="log" aria-label="Messages" ref={log}>
            {messages.map((message) => (
              <p key={message.id} className={`${css.message ?? ""} ${css[message.from] ?? ""}`}>
                {message.text}
              </p>
            ))}
          </div>
        </div>
      </div>
      <form
        className={css.form}
        onSubmit={(event) => {
          event.preventDefault();
          const message = text.trim();
          if (message === "" || locked || waiting !== null) return;
          setText("");
          setSent((n) => n + 1);
          onSend(message);
        }}
      >
        <label htmlFor="ask">
          {locked
            ? "You can change the team when this run has ended"
            : (waiting ?? tip)}
        </label>
        <div className={css.line}>
          <input
            id="ask"
            value={text}
            maxLength={2000}
            autoComplete="off"
            placeholder="Tell it what to do"
            disabled={locked}
            onChange={(event) => {
              setText(event.target.value);
            }}
          />
          <button type="submit" aria-label="Send" disabled={locked} aria-disabled={waiting !== null}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 19V5M6 11l6-6 6 6" />
            </svg>
          </button>
        </div>
      </form>
    </aside>
  );
}
