import type { LeftOutDocument, NewDocument, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./Documents.module.css";
import { DOCUMENTS_REQUIRED } from "./settings";

/** The API takes no more for one run. */
const MOST = 100;

interface Props {
  /** Those the next run would read, or those that the run shown has read */
  documents: (NewDocument | RunDocument)[];
  /** Stored ones that were too long for the run shown */
  leftOut: LeftOutDocument[];
  /** Nothing can change right now */
  disabled: boolean;
  onAdd: () => void;
  /** Missing while a run is shown: what it read cannot change */
  onRemove?: ((place: number) => void) | undefined;
}

export function Documents({ documents, leftOut, disabled, onAdd, onRemove }: Props) {
  return (
    <section aria-label="Documents" className={css.documents}>
      <div className={css.top}>
        <div>
          <h2>Documents</h2>
          <p>
            {onRemove
              ? DOCUMENTS_REQUIRED || documents.length > 0
                ? "The agents read these and nothing else. They cannot search the web."
                : "Without any here, the agents read what is stored about this company."
              : "What the agents of this run have read."}
          </p>
        </div>
        {onRemove && (
          <Button disabled={disabled || documents.length >= MOST} onClick={onAdd}>
            Add a document
          </Button>
        )}
      </div>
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

function Source({ document }: { document: LeftOutDocument }) {
  return (
    <span>
      <ExternalLink address={document.url}>{document.title}</ExternalLink>
      <span className={css.date}>{showDate(document.published_at)}</span>
    </span>
  );
}
