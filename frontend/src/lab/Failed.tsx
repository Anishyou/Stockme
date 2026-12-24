import { sentence } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./Failed.module.css";

/** Stands where one part of the page is missing, so that the others can still be read. */
export function Failed({
  what,
  problem,
  onRetry,
}: {
  what: string;
  problem: string;
  onRetry: () => void;
}) {
  return (
    <div role="status" className={css.failed}>
      <p>
        {what} could not be loaded. {sentence(problem)}
      </p>
      <Button look="quiet" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}
