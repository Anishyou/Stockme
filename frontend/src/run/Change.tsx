import type { Change, RunClaim, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { ExternalLink } from "../ui/ExternalLink";
import { State, type Tone } from "../ui/State";
import css from "./Change.module.css";
import { compareWording, type Part } from "./wording";

const KINDS: Record<Change["kind"], string> = {
  outlook: "Outlook",
  promise: "Promise",
  risk: "Risk",
  other: "Something else",
};

/** It is how an agent reads it, and nothing that was measured. */
const DIRECTIONS: Record<Change["direction"], string> = {
  better: "Read as better",
  worse: "Read as worse",
  unclear: "Better or worse is unclear",
};

const TONES: Partial<Record<Change["direction"], Tone>> = { better: "good", worse: "bad" };

export const reportOf = (documents: RunDocument[], mark: "newest" | "earlier") =>
  documents.find((document) => document.report === mark);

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
  const marked = before && after ? compareWording(before.text, after.text) : null;
  const plain = (text: string): Part[] => [{ text, isDifferent: false }];
  const tone = TONES[direction];
  const source = (name: string | undefined, mark: "newest" | "earlier") =>
    documents.find((document) => document.name === name) ?? reportOf(documents, mark);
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
          parts={before && (marked?.before ?? plain(before.text))}
          missing="Not mentioned here, says the agent."
          source={source(before?.document, "earlier")}
        />
        <Side
          label="Now"
          parts={after && (marked?.after ?? plain(after.text))}
          missing="Not mentioned any more, says the agent."
          source={source(after?.document, "newest")}
        />
      </div>
    </article>
  );
}

function Side({
  label,
  parts,
  missing,
  source,
}: {
  label: string;
  /** Null if the agent found nothing like it in this report */
  parts: Part[] | null;
  missing: string;
  source: RunDocument | undefined;
}) {
  return (
    <div className={css.side}>
      <p className={css.label}>{label}</p>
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
      {source && (
        <p className={css.source}>
          <ExternalLink address={source.url}>{source.title}</ExternalLink>, {showDate(source.published_at)}
        </p>
      )}
    </div>
  );
}
