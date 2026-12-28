import type { Horizon, SubjectKind } from "../api/types";

/** What stays in the address, so that a reload brings the same screen back. */
export interface Place {
  kind: SubjectKind;
  /** The number of the report or of the price question, if there is one */
  event: number | null;
  /** The company that was chosen, as long as nothing with a number was */
  company: number | null;
  /** How far ahead, only for a share */
  horizon: Horizon;
  /** The draft begins with one model alone instead of the usual team. */
  alone: boolean;
  run: number | null;
}

export const id = (value: string | null) => (value && /^[1-9]\d{0,8}$/.test(value) ? Number(value) : null);

const SPANS: Horizon[] = ["week", "month", "quarter"];

export function readAddress(address = window.location.search): Place {
  const query = new URLSearchParams(address.slice(address.indexOf("?") + 1));
  const price = id(query.get("price"));
  const event = price ?? id(query.get("event"));
  const isEarnings = price === null && (event !== null || query.has("earnings"));
  return {
    kind: isEarnings ? "earnings" : "price",
    event,
    company: event === null ? id(query.get(isEarnings ? "earnings" : "share")) : null,
    horizon: SPANS.find((span) => span === query.get("in")) ?? "week",
    alone: query.has("alone"),
    run: id(query.get("run")),
  };
}

/** What nobody has chosen anything for */
export const EMPTY: Place = { kind: "price", event: null, company: null, horizon: "week", alone: false, run: null };

export function addressOf({ kind, event, company, horizon, alone, run }: Place): string {
  const query = new URLSearchParams();
  const isPrice = kind === "price";
  if (event !== null) query.set(isPrice ? "price" : "event", String(event));
  else if (isPrice && company !== null) {
    query.set("share", String(company));
    query.set("in", horizon);
  } else if (!isPrice) query.set("earnings", company === null ? "" : String(company));
  if (run !== null) query.set("run", String(run));
  else if (alone) query.set("alone", "");
  const search = query.toString().replaceAll(/=(?=&|$)/g, "");
  return search ? `/?${search}` : "/";
}

/** Where agents work on something that has a number, and one of its runs */
export const runLink = (kind: SubjectKind, event: number, run: number | null = null) =>
  addressOf({ ...EMPTY, kind, event, run });

/** The same with a draft of one model alone. It starts nothing. */
export const aloneLink = (kind: SubjectKind, event: number) =>
  addressOf({ ...EMPTY, kind, event, alone: true });

/** Where a share is asked about, with the company chosen already */
export const shareLink = (company: number) => addressOf({ ...EMPTY, kind: "price", company });

/** Going to a run or away from one is a step that the Back button takes back. */
export function writeAddress(place: Place) {
  const address = addressOf(place);
  if (readAddress().run === place.run) window.history.replaceState(null, "", address);
  else window.history.pushState(null, "", address);
}
