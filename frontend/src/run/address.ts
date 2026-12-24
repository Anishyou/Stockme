import type { SubjectKind } from "../api/types";

/** What is on the screen stays in the address, so a reload brings it back. */
export interface Place {
  kind: SubjectKind;
  /** The number of the report or of the price question */
  event: number | null;
  run: number | null;
}

export const id = (value: string | null) => (value && /^[1-9]\d{0,8}$/.test(value) ? Number(value) : null);

export function readAddress(): Place {
  const query = new URLSearchParams(window.location.search);
  const price = id(query.get("price"));
  return {
    kind: price === null ? "earnings" : "price",
    event: price ?? id(query.get("event")),
    run: id(query.get("run")),
  };
}

/** Of the Run screen, for something to forecast and one of its runs */
export function runLink(kind: SubjectKind, event: number | null, run: number | null = null): string {
  const query = new URLSearchParams();
  if (event !== null) query.set(kind === "price" ? "price" : "event", String(event));
  if (run !== null) query.set("run", String(run));
  const search = query.toString();
  return search ? `/?${search}` : "/";
}

/** Going to a run or away from one is a step that the Back button takes back. */
export function writeAddress({ kind, event, run }: Place) {
  const before = readAddress();
  const address = runLink(kind, event, run);
  if (before.run === run) window.history.replaceState(null, "", address);
  else window.history.pushState(null, "", address);
}
