import { Fragment } from "react";
import type { Change, RunClaim, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { ExternalLink } from "../ui/ExternalLink";
import { State, type Tone } from "../ui/State";
import css from "./Change.module.css";
import { compareWording, hasMarks, type Part } from "./wording";

const KINDS: Record<Change["kind"], string> = {
  outlook: "Outlook",
  promise: "Promise",
  risk: "Risk",
  other: "Other",
};

/** It is how an agent reads it, and nothing that was measured. */
const DIRECTIONS: Record<Change["direction"], string> = {
  better: "Read as better",
  worse: "Read as worse",
  unclear: "Better or worse is unclear",
};

const TONES: Partial<Record<Change["direction"], Tone>> = { better: "good", worse: "bad" };

/** All parts of one of the two reports */
const reportOf = (documents: RunDocument[], mark: "newest" | "earlier") =>
  documents.filter((document) => document.report === mark);

/** The marks are only there if both sides have a passage and enough of the two is the same. */
const wordingOf = ({ before, after }: Change) =>
  before && after ? compareWording(before.text, after.text) : null;

export function isMarked(change: Change): boolean {
  const wording = wordingOf(change);
  return wording !== null && hasMarks(wording);
}

/** The title of a report as a link, or of each of its parts */
export function ReportLinks({ documents, mark }: { documents: RunDocument[]; mark: "newest" | "earlier" }) {
  return reportOf(documents, mark).map((part, i) => (
    <Fragment key={part.name}>
      {i > 0 && ", "}
      <ExternalLink address={part.url}>{part.title}</ExternalLink>
    </Fragment>
  ));
}

/** Both reports once, so that no change has to name them again. */
export function BothReports({ documents }: { documents: RunDocument[] }) {
  return (
    <dl className={css.reports}>
      {(["earlier", "newest"] as const).map((mark) => {
        const [first] = reportOf(documents, mark);
        return (
          first && (
            <div key={mark}>
              <dt>{mark === "earlier" ? "Before" : "Now"}</dt>
              <dd>
                <ReportLinks documents={documents} mark={mark} />, {showDate(first.published_at)}
              </dd>
            </div>
          )
        );
      })}
    </dl>
  );
}

/** One finding: what changed in a sentence, the old wording on the left and the new on the right. */
export function ChangeFound({
  claim,
  change,
  documents,
  level: Heading,
}: {
  claim: RunClaim;
  change: Change;
  documents: RunDocument[];
  level: "h3" | "p";
}) {
  const { before, after, kind, direction } = change;
  const marked = wordingOf(change);
  const plain = (text: string): Part[] => [{ text, isDifferent: false }];
  const tone = TONES[direction];
  const source = (name: string | undefined, mark: "newest" | "earlier") =>
    documents.find((document) => document.name === name) ?? reportOf(documents, mark)[0];
  return (
    <article className={css.change}>
      <Heading className={css.text}>
        <bdi>{claim.text}</bdi>
      </Heading>
      <p className={css.about}>
        <span>{KINDS[kind]}</span>
        {tone ? <State tone={tone}>{DIRECTIONS[direction]}</State> : <span>{DIRECTIONS[direction]}</span>}
      </p>
      <div className={css.sides}>
        <Side
          label="Before"
          isOld
          parts={before && (marked?.before ?? plain(before.text))}
          missing="Not in the earlier report, says the agent."
          source={source(before?.document, "earlier")}
        />
        <Side
          label="Now"
          parts={after && (marked?.after ?? plain(after.text))}
          missing="No longer in the newest report, says the agent."
          source={source(after?.document, "newest")}
        />
      </div>
    </article>
  );
}

function Side({
  label,
  isOld = false,
  parts,
  missing,
  source,
}: {
  label: string;
  isOld?: boolean;
  /** Null if the agent found nothing like it in this report */
  parts: Part[] | null;
  missing: string;
  source: RunDocument | undefined;
}) {
  return (
    <div className={`${css.side ?? ""} ${isOld ? (css.old ?? "") : ""}`}>
      <p className={css.label}>
        {label}
        {source && ` · ${showDate(source.published_at)}`}
      </p>
      {parts ? (
        <blockquote>
          <bdi>
            {parts.map((part, i) => (
              <span key={i}>
                {i > 0 && " "}
                {part.isDifferent ? <mark>{part.text}</mark> : part.text}
              </span>
            ))}
          </bdi>
        </blockquote>
      ) : (
        <p className={css.missing}>{missing}</p>
      )}
    </div>
  );
}
