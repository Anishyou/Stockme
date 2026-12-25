import { useEffect, useRef, useState, type ReactNode } from "react";
import { decide } from "../api/lookingBack";
import { messageOf } from "../api/request";
import type { Idea, IdeaDecision } from "../api/types";
import { sentence } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./InLab.module.css";
import { whoFor } from "./words";

/** One idea with the owner's yes or no to it. Both can be undone, and nothing else happens. */
export function IdeaCard({
  idea,
  from,
  onNews,
}: {
  idea: Idea;
  /** The forecast it came from */
  from: ReactNode;
  /** Loads the list again. Without it, the card keeps the new decision by itself. */
  onNews?: (() => void) | undefined;
}) {
  const [own, setOwn] = useState<IdeaDecision | null>(null);
  const decision = own ?? idea.decision;
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const buttons = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  // The button that was pressed goes away, and the card may move in the list.
  useEffect(() => {
    if (pressed.current) buttons.current?.querySelector("button")?.focus();
    pressed.current = false;
  }, [decision]);

  async function take(next: IdeaDecision) {
    setSending(true);
    setProblem(null);
    try {
      await decide(idea.look_back_id, next);
      pressed.current = true;
      if (onNews) onNews();
      else setOwn(next);
    } catch (error) {
      setProblem(messageOf(error));
    }
    setSending(false);
  }

  return (
    <article className={`${css.idea ?? ""} ${decision === "dropped" ? (css.dropped ?? "") : ""}`}>
      <h4>For {whoFor(idea.agent)}</h4>
      <p>
        <bdi>{idea.change}</bdi>
      </p>
      <p className={css.small}>
        What to expect: <bdi>{idea.effect}</bdi>
      </p>
      <p className={css.small}>From {from}</p>
      <div ref={buttons} className={css.buttons}>
        {decision === "undecided" ? (
          <>
            <Button idle={sending} onClick={() => void take("worth_testing")}>
              Worth testing
            </Button>
            <Button idle={sending} onClick={() => void take("dropped")}>
              Drop
            </Button>
          </>
        ) : (
          <>
            <strong role="status">{decision === "dropped" ? "Dropped" : "Worth testing"}</strong>
            <Button look="quiet" idle={sending} onClick={() => void take("undecided")}>
              Undo
            </Button>
          </>
        )}
      </div>
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(problem)}
        </p>
      )}
    </article>
  );
}
