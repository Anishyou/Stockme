import { id, readAddress } from "../run/address";

/** With a version, such as "12:1", it opens at that forecast. */
export const reportLink = (event: number, version?: string | null) =>
  `/reports?event=${event}${version ? `&${new URLSearchParams({ version }).toString()}` : ""}`;

/** Where a report date can be added, with its company chosen already */
export const addLink = (company: number) => `/reports?add=${company}`;

/** The company in such an address, or null */
export const readAdd = () => id(new URLSearchParams(window.location.search).get("add"));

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
  window.history.replaceState(null, "", reportLink(event, version));
}
