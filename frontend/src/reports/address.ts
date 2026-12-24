import { readAddress } from "../run/address";

export const reportLink = (event: number) => `/reports?event=${event}`;
export const runLink = (event: number, run?: number) =>
  `/?event=${event}${run === undefined ? "" : `&run=${run}`}`;

export interface Place {
  /** Null shows the list. 0 stands for an address that names no report. */
  event: number | null;
  /** The version whose forecast was chosen, if one was, such as "12:1" */
  version: string | null;
}

export function readPlace(): Place {
  const query = new URLSearchParams(window.location.search);
  return {
    event: readAddress().event ?? (query.has("event") ? 0 : null),
    version: query.get("version"),
  };
}

/** Stays in the address, so that a reload shows the same. It is no step for the Back button. */
export function writeVersion(event: number, version: string) {
  const query = new URLSearchParams({ version });
  window.history.replaceState(null, "", `${reportLink(event)}&${query.toString()}`);
}
