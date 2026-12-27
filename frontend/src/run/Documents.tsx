import { useEffect, useRef, type ReactNode } from "react";
import type { LeftOutDocument, NewDocument, Reading, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { ONLY_PRICES, readOnlyPrices, titleOf } from "../lib/pastPrices";
import { count, list } from "../lib/words";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./Documents.module.css";

/** The API takes no more for one run. */
const MOST = 100;

interface Props {
  /** Those the next run would read, or those that the run shown has read */
  documents: (NewDocument | RunDocument)[];
  /** What the next run would read without any added by hand. Null if it is not known. */
  reading: Reading | null;
  /** The service is being asked for it */
  looking: boolean;
  /** Stored ones that the run shown did not get */
  leftOut: LeftOutDocument[];
  /** Nothing can change right now */
  disabled: boolean;
  onAdd: () => void;
  /** A draft that has to read exactly what the agents have read */
  sameAsAgents?: boolean;
  /** Missing while a run is shown: what it read cannot change */
  onRemove?: ((place: number) => void) | undefined;
  /** Whether an agent of the team, or of the run shown, compares two reports */
  compares: boolean;
  /** They are those of a draft and not of a run */
  isNext: boolean;
  /** Those of the draft that would be gone after a reload */
  unkept?: NewDocument[];
  /** Added by hand for another question about the same company. They stay there. */
  elsewhere?: NewDocument[];
  /** Null if there is no question yet that they could be used for */
  onUseElsewhere?: (() => void) | null;
  /** What helps if there is nothing to read */
  children?: ReactNode;
}

/** One agent gets it for this alone. A model without analysts reads it like the others. */
const earlierReport = (compares: boolean) =>
  `the report before the newest one${compares ? ", only to compare the two" : ""}`;

/** Which documents the next run gets. Those added by hand take the place of the stored ones. */
function nextRunReads({ documents, reading, looking, sameAsAgents, compares }: Props) {
  if (sameAsAgents) {
    const which = documents.length > 0 ? count(documents.length, "document") : "documents";
    return `Reads the same ${which} as the agents did, so that the two can be compared.`;
  }
  if (documents.length > 0) {
    return "The agents read these and past share prices, not what is stored about the company. They cannot search the web.";
  }
  if (looking) return "Looking up what is stored about this company.";
  if (reading === null) return "The agents read what is stored about this company.";
  if (reading.problem === "all_too_long") {
    return "What is stored about this company is too long for a run. The agents cannot search the web.";
  }
  if (reading.problem) return "None yet. The agents cannot search the web.";
  if (reading.prices_alone) {
    const kept = reading.left_out > 0 ? "What is stored about this company is too long for a run" : "No news and no filing is stored about this company";
    return `${kept}, so the agents only read its past share prices. If you add your own documents, they read those as well.`;
  }
  const { documents: stored, left_out: tooMany } = reading;
  const earlier = reading.with_earlier_report ? `, among them ${earlierReport(compares)}` : "";
  const without = tooMany > 0 ? `${tooMany} more would not fit. ` : "";
  return `The agents read the ${count(stored, "document")} stored about this company${earlier}. ${without}If you add your own, they read only those. Past share prices come on top, if there are any.`;
}

export function Documents(props: Props) {
  const { documents, leftOut, disabled, onAdd, onRemove, isNext, sameAsAgents, compares, children, unkept = [], elsewhere = [] } = props;
  const allTooLong = leftOut.every(({ because }) => because === "too_long");
  const section = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  /** Where a document has just been removed. Its button can be gone, and the focus with it. */
  const removed = useRef<number | null>(null);
  useEffect(() => {
    const place = removed.current;
    if (place === null) return;
    removed.current = null;
    if (document.activeElement !== document.body) return;
    const buttons = section.current?.querySelectorAll<HTMLButtonElement>("li button") ?? [];
    (buttons[Math.min(place, buttons.length - 1)] ?? heading.current)?.focus();
  }, [documents]);
  return (
    <section ref={section} aria-label="Documents" className={css.documents}>
      <div className={css.top}>
        <div>
          <h2 ref={heading} tabIndex={-1}>Documents</h2>
          <p>
            {isNext
              ? nextRunReads(props)
              : readOnlyPrices(documents)
                ? ONLY_PRICES
                : "What the agents of this run have read."}
          </p>
        </div>
        {isNext && !sameAsAgents && (
          <Button disabled={disabled || documents.length >= MOST} onClick={onAdd}>
            Add a document
          </Button>
        )}
      </div>
      {children}
      {unkept.length > 0 && (
        <p role="status" className={css.unkept}>
          This browser cannot keep {list(unkept.map(({ title }) => `“${title}”`))}. A run you start now still gets{" "}
          {unkept.length > 1 ? "them, but they are" : "it, but it is"} gone when you reload or leave this page.
        </p>
      )}
      {elsewhere.length > 0 && (
        <div className={css.elsewhere}>
          <p role="status">
            {elsewhere.length > 1 ? `${elsewhere.length} documents that you added are` : `“${elsewhere[0]?.title ?? ""}” is`} kept
            with another question about this company.
          </p>
          {props.onUseElsewhere && (
            <Button
              disabled={disabled}
              onClick={() => {
                // This button goes away with what it offers.
                heading.current?.focus();
                props.onUseElsewhere?.();
              }}
            >
              Use {elsewhere.length > 1 ? "them" : "it"} here too
            </Button>
          )}
        </div>
      )}
      {onRemove && documents.length >= MOST && (
        <p className={css.date}>A run takes at most {MOST} documents.</p>
      )}
      {documents.length > 0 && (
        <ul className={css.list}>
          {documents.map((document, place) => (
            <li key={place}>
              <Source document={document} compares={compares} />
              {onRemove && (
                <Button
                  look="quiet"
                  disabled={disabled}
                  aria-label={`Remove ${titleOf(document)}`}
                  onClick={() => {
                    removed.current = place;
                    onRemove(place);
                  }}
                >
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {leftOut.length > 0 && (
        <details className={css.leftOut}>
          <summary>
            {count(leftOut.length, "stored document")} left out
            {allTooLong && ", too long for this run"}
          </summary>
          <ul className={css.list}>
            {leftOut.map((document, place) => (
              <li key={place}>
                <Source document={document} compares={compares} why={allTooLong ? null : WHY[document.because]} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/** Why a run did not get it */
const WHY: Record<LeftOutDocument["because"], string> = {
  too_long: "too long for this run",
  earlier_report: "the report before the newest one, which this team has nobody to compare",
};

function Source({
  document,
  compares,
  why = null,
}: {
  document: NewDocument | LeftOutDocument | RunDocument;
  compares: boolean;
  /** Why the run did not get it, if it did not */
  why?: string | null;
}) {
  return (
    <span>
      <ExternalLink address={document.url}>{titleOf(document)}</ExternalLink>
      <span className={css.date}>
        {showDate(document.published_at)}
        {"report" in document && document.report === "earlier" && `, ${earlierReport(compares)}`}
        {why && `, ${why}`}
      </span>
    </span>
  );
}
