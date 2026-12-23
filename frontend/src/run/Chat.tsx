import { useEffect, useRef, useState, type ReactNode } from "react";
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
  onSend: (text: string) => void;
  /** The cost and the button to start, below the last message */
  children: ReactNode;
}

export function Chat({ messages, locked, onSend, children }: Props) {
  const [text, setText] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const last = messages.at(-1)?.id;

  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [last]);

  return (
    <aside className={css.chat}>
      <div ref={list} className={css.scroll}>
        <h2>Chat</h2>
        <div className={css.messages} role="log" aria-label="Messages">
          {messages.map((message) => (
            <p key={message.id} className={`${css.message ?? ""} ${css[message.from] ?? ""}`}>
              {message.from === "problem" && <strong>That did not work. </strong>}
              {message.text}
            </p>
          ))}
        </div>
      </div>
      <div className={css.next}>{children}</div>
      <form
        className={css.form}
        onSubmit={(event) => {
          event.preventDefault();
          const message = text.trim();
          if (message === "" || locked) return;
          setText("");
          onSend(message);
        }}
      >
        <label htmlFor="ask">
          {locked
            ? "You can change the lineup when this run has ended"
            : 'Try "research SAP with 5 judges" or "use 9 judges"'}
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
          <button type="submit" aria-label="Send" disabled={locked}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 19V5M6 11l6-6 6 6" />
            </svg>
          </button>
        </div>
      </form>
    </aside>
  );
}
