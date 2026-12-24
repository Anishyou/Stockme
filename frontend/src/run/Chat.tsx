import { useState } from "react";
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

/** The second way to set up a run. The first are the choices beside the start button. */
export function Chat({
  messages,
  locked,
  waiting,
  tip,
  onSend,
}: Props) {
  const [text, setText] = useState("");

  return (
    <aside className={css.chat}>
      <div className={css.scroll}>
        <div className={css.talk}>
          <h2>Set up by typing</h2>
          <div className={css.messages} role="log" aria-label="Messages">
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
