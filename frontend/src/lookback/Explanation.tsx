import type { IdeaDecision, LookBack } from "../api/types";
import { showDate, showMoment } from "../lib/dates";
import { modelName, withModelNames } from "../lib/models";
import { count, sentence } from "../lib/words";
import { ExternalLink } from "../ui/ExternalLink";
import { TestMark } from "../ui/TestBand";
import css from "./LookingBack.module.css";
import { IN_LAB, spentText, whoFor } from "./words";

const DECIDED: Record<IdeaDecision, string> = {
  undecided: "Decide in the Lab",
  worth_testing: "Worth testing, see the Lab",
  dropped: "Dropped, see the Lab",
};

/** What one agent wrote. All of it is text of a model, so it is only ever shown as text. */
export function Explanation({ one }: { one: LookBack }) {
  const { points, idea } = one;
  return (
    <article className={css.explanation}>
      {one.about_earlier_result && (
        <p className={css.earlierResult}>
          This was about the result before it was corrected. It no longer counts.
        </p>
      )}
      <p className={css.text}>
        <bdi>{one.explanation}</bdi>
      </p>
      <p className={css.cause}>
        <span>Cause</span> <strong>{one.cause_text}</strong>
      </p>
      {points.length > 0 && (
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
                <ExternalLink address={point.url}>{point.title}</ExternalLink>, {showDate(point.published_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {idea && (
        <p className={css.idea}>
          <strong>An idea for {whoFor(idea.agent)}:</strong> <bdi>{idea.change}</bdi> Expected: <bdi>{idea.effect}</bdi>{" "}
          <a href={`/lab#${IN_LAB}`}>{DECIDED[idea.decision]}</a>
        </p>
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

/** Who wrote it, when, for how much, and how much of the news it knew */
function footOf(one: LookBack): string {
  const dropped = one.points_dropped;
  return [
    `By ${modelName(one.model)}${one.by_itself ? " without being asked" : ""}, ${showMoment(one.finished_at ?? one.started_at)}.`,
    spentText(one),
    one.later_documents > 0
      ? `It read ${count(one.later_documents, "document")} from after the lock.`
      : "No document from after the lock was stored, so it had to do without.",
    one.day_was_over ? "" : "The day after the result was not over yet, so later news is missing.",
    dropped > 0
      ? `${count(dropped, "point")} without a known source ${dropped === 1 ? "was" : "were"} left out.`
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
