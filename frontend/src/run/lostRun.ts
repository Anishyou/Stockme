import { ApiError } from "../api/request";
import { listRuns } from "../api/runs";
import type { EventRun } from "../api/types";

/** A start that is still on its way to the service gets this long to show up in the list. */
const LOOK_FOR = 60_000;
const EVERY = 3000;
const LONGEST_PAUSE = 15_000;

const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

/**
 * Looks for the run that a start may have made although its answer got lost. It takes one
 * newer than all that were known at the click, or else one that is on. It asks until the
 * service answers and then for about a minute, because a second click could pay for the same
 * thing twice.
 */
export async function findLostRun(
  event: number,
  /** The highest number of a run before the click, or null if it was not known */
  newest: number | null,
  gone: AbortSignal,
): Promise<EventRun | "none" | "unknown"> {
  let firstLook: number | null = null;
  let failures = 0;
  while (!gone.aborted) {
    try {
      const runs = await listRuns(event);
      const found =
        runs.find((run) => newest !== null && run.id > newest) ??
        runs.find((run) => run.status === "running");
      if (found) return found;
      firstLook ??= Date.now();
      if (Date.now() - firstLook >= LOOK_FOR) return "none";
      await pause(EVERY);
    } catch (error) {
      if (!(error instanceof ApiError) || !error.lost) return "unknown";
      await pause(Math.min(1000 * 2 ** failures, LONGEST_PAUSE));
      failures += 1;
    }
  }
  return "unknown";
}
