import { useEffect, useRef, useState, type ReactNode } from "react";
import { decide } from "../api/lookingBack";
import { messageOf } from "../api/request";
import type { Idea, IdeaDecision } from "../api/types";
import { list, sentence } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./InLab.module.css";
import { TestIdea, draftOf } from "./TestIdea";
import { whoFor } from "./words";

/**
 * One idea with the owner's yes or no to it. Both can be undone, and nothing else happens. One
 * that is worth testing can become a new team, with the text that the owner saves.
 */
export function IdeaCard({
  idea,
  from,
  team,
  onNews,
}: {
  idea: Idea;
  /** The forecast it came from */
  from: ReactNode;
  /** The team that made it */
  team: number;
  /** Loads the list again. Without it, the card keeps the new decision by itself. */
  onNews?: (() => void) | undefined;
}) {
  const [own, setOwn] = useState<IdeaDecision | null>(null);
  const decision = own ?? idea.decision;
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  // Until it is saved or the page is left, also with the form closed.
  const [draft, setDraft] = useState(() => draftOf(idea, team));
  const [made, setMade] = useState<number[]>([]);
  const versions = [...new Set([...idea.versions, ...made])];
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
      {versions.length > 0 && (
        <p className={css.small}>Made from it: {list(versions.map((id) => `team ${id}`))}.</p>
      )}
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
            {decision === "worth_testing" && (
              <Button
                idle={sending}
                onClick={() => {
                  setTesting(true);
                }}
              >
                Test this idea
              </Button>
            )}
          </>
        )}
      </div>
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(problem)}
        </p>
      )}
      {testing && (
        <TestIdea
          idea={idea}
          draft={draft}
          onDraft={setDraft}
          onSaved={(id) => {
            setDraft(draftOf(idea, team));
            setMade((before) => [...before, id]);
          }}
          onClose={() => {
            setTesting(false);
          }}
        />
      )}
    </article>
  );
}
