import type { NewDocument, RunDocument } from "../api/types";
import { showDate } from "../lib/dates";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./Documents.module.css";
import { DOCUMENTS_REQUIRED } from "./settings";

interface Props {
  /** Those the next run would read, or those that the run shown has read */
  documents: (NewDocument | RunDocument)[];
  onAdd: () => void;
  /** Missing while a run is shown: what it read cannot change */
  onRemove?: ((place: number) => void) | undefined;
}

export function Documents({ documents, onAdd, onRemove }: Props) {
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
        {onRemove && <Button onClick={onAdd}>Add a document</Button>}
      </div>
      {documents.length > 0 && (
        <ul className={css.list}>
          {documents.map((document, place) => (
            <li key={place}>
              <span>
                <ExternalLink address={document.url}>{document.title}</ExternalLink>
                <span className={css.date}>{showDate(document.published_at)}</span>
              </span>
              {onRemove && (
                <Button
                  look="quiet"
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
    </section>
  );
}
