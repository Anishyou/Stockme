import { useEffect, useRef, type ReactNode } from "react";
import type { LeftOutDocument, NewDocument, Reading, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { count } from "../lib/words";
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
  /** Stored ones that were too long for the run shown */
  leftOut: LeftOutDocument[];
  /** Nothing can change right now */
  disabled: boolean;
  onAdd: () => void;
  /** A draft that has to read exactly what the agents have read */
  sameAsAgents?: boolean;
  /** Missing while a run is shown: what it read cannot change */
  onRemove?: ((place: number) => void) | undefined;
  /** They are those of a draft and not of a run */
  isNext: boolean;
  /** What helps if there is nothing to read */
  children?: ReactNode;
}

/** Which documents the next run gets. Those added by hand take the place of the stored ones. */
function nextRunReads({ documents, reading, looking, sameAsAgents }: Props) {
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
  const { documents: stored, left_out: tooMany } = reading;
  const without = tooMany > 0 ? `${tooMany} more would not fit. ` : "";
  return `The agents read the ${count(stored, "document")} stored about this company. ${without}If you add your own, they read only those.`;
}

export function Documents(props: Props) {
  const { documents, leftOut, disabled, onAdd, onRemove, isNext, sameAsAgents, children } = props;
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
      {onRemove && documents.length >= MOST && (
        <p className={css.date}>A run takes at most {MOST} documents.</p>
      )}
      {documents.length > 0 && (
        <ul className={css.list}>
          {documents.map((document, place) => (
            <li key={place}>
              <Source document={document} />
              {onRemove && (
                <Button
                  look="quiet"
                  disabled={disabled}
                  aria-label={`Remove ${document.title}`}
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
            {count(leftOut.length, "stored document")} left out, too long for this run
          </summary>
          <ul className={css.list}>
            {leftOut.map((document, place) => (
              <li key={place}>
                <Source document={document} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function Source({ document }: { document: LeftOutDocument | RunDocument }) {
  return (
    <span>
      <ExternalLink address={document.url}>{document.title}</ExternalLink>
      <span className={css.date}>
        {showDate(document.published_at)}
        {"report" in document && document.report === "earlier" && ", the report before the newest one, only to compare the two"}
      </span>
    </span>
  );
}
