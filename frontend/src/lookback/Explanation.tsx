import type { IdeaDecision, LookBack } from "../api/types";
import { useMedia } from "../lib/browser";
import { showDate, showMoment } from "../lib/dates";
import { modelName, withModelNames } from "../lib/models";
import { titleOf } from "../lib/pastPrices";
import { count, sentence } from "../lib/words";
import { ExternalLink } from "../ui/ExternalLink";
import { TestMark } from "../ui/TestBand";
import css from "./LookingBack.module.css";
import { spentText, whoFor } from "./words";

const NARROW = "(max-width: 600px)";

/** What one agent wrote. All of it is text of a model, so it is only ever shown as text. */
export function Explanation({
  one,
  lab,
  replaced,
}: {
  one: LookBack;
  /** Where its idea stands in the Lab, for the one that counts there */
  lab?: string;
  /** Why it is not the one that counts */
  replaced?: string;
}) {
  const { points, idea } = one;
  return (
    <article className={css.explanation}>
      {replaced && <p className={one.about_earlier_result ? css.earlierResult : css.quiet}>{replaced}</p>}
      <p className={css.text}>
        <bdi>{one.explanation}</bdi>
      </p>
      {!one.day_was_over && (
        <p className={css.quiet}>The day after the result was not over yet, so later news is missing.</p>
      )}
      <p className={css.cause}>
        <span>Main reason</span> <strong>{one.cause_text}</strong>
      </p>
      {points.length > 0 && <Points points={points} />}
      {idea && (
        <div className={css.idea}>
          <p>
            <strong>An idea for {whoFor(idea.agent)}:</strong> <bdi>{idea.change}</bdi> Expected:{" "}
            <bdi>{idea.effect}</bdi>
          </p>
          <Decided decision={idea.decision} lab={lab} />
        </div>
      )}
      <p className={css.foot}>
        {one.made_up && (
          <>
            <TestMark />{" "}
          </>
        )}
        {footOf(one)}
      </p>
    </article>
  );
}

/** What became of an idea. One that no longer counts and was never sorted is not in the Lab. */
function Decided({ decision, lab }: { decision: IdeaDecision; lab: string | undefined }) {
  if (decision === "undecided") {
    return lab ? (
      <p className={css.quiet}>
        It changes nothing by itself. <a href={lab}>Sort it in the Lab</a>
      </p>
    ) : null;
  }
  return (
    <p className={css.quiet}>
      {decision === "dropped" ? "You dropped it in " : "You marked it worth testing in "}
      {lab ? <a href={lab}>the Lab</a> : "the Lab"}.
    </p>
  );
}

/** On a phone they are closed at first, so that the reason and the idea are not far apart. */
function Points({ points }: { points: LookBack["points"] }) {
  const isNarrow = useMedia(NARROW);
  const list = (
    <ul className={css.points}>
      {points.map((point, i) => (
        <li key={i}>
          <bdi>{point.text}</bdi>
          <span className={css.source}>
            {point.claim !== null && (
              <>
                Claim of {whoFor(point.role ?? "")}: <bdi>“{point.claim}”</bdi>{" "}
              </>
            )}
            {point.kind === "later" ? "Published after the lock" : "Known before the lock"}:{" "}
            <ExternalLink address={point.url}>{titleOf(point)}</ExternalLink>, {showDate(point.published_at)}
          </span>
        </li>
      ))}
    </ul>
  );
  if (!isNarrow) return list;
  return (
    <details className={css.more}>
      <summary>What it rests on ({points.length})</summary>
      {list}
    </details>
  );
}

/** Who wrote it, when, for how much, and how much of the news it knew */
function footOf(one: LookBack): string {
  const dropped = one.points_dropped;
  return [
    `By ${modelName(one.model)}${one.by_itself ? ", started by itself" : ""}, ${showMoment(one.finished_at ?? one.started_at)}.`,
    spentText(one),
    one.later_documents > 0
      ? `It read ${count(one.later_documents, "document")} from after the lock.`
      : "No document from after the lock was stored, so it had to do without.",
    dropped > 0
      ? `${count(dropped, "point")} ${dropped === 1 ? "was" : "were"} left out, because ${dropped === 1 ? "it named no known source or was one too many" : "they named no known source or were too many"}.`
      : "",
  ]
    .filter(Boolean)
    .join(" ");
}

export const Failed = ({ one }: { one: LookBack }) => (
  <p className={css.failed}>
    <strong>Looking back did not work.</strong> {sentence(withModelNames(one.error ?? ""))} {spentText(one)}
  </p>
);
