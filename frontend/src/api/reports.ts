import { byName } from "../lib/words";
import { request } from "./request";
import { runsOf } from "./runs";
import type {
  Collected,
  Company,
  CompanyListed,
  EarningsEvent,
  EventRun,
  NewCompany,
  NewReport,
  NewResult,
  Report,
  ReportChange,
  ReportDetail,
  Result,
  Source,
  SubjectKind,
  WhoSaysWhat,
} from "./types";

/** One answer for a question about a share, and up to two for a report */
export const showWhoSaysWhat = async (kind: SubjectKind, id: number): Promise<WhoSaysWhat[]> =>
  kind === "price"
    ? [await request<WhoSaysWhat>("GET", `/price-questions/${id}/who-says-what`)]
    : request<WhoSaysWhat[]>("GET", `/events/${id}/who-says-what`);

const PAGE = 500;
/** The first collection of a company can take minutes. */
const COLLECTING = 600_000;

/** The API gives at most 500 at a time, and the oldest reports first. */
export async function all<T>(path: string): Promise<T[]> {
  const found: T[] = [];
  for (;;) {
    const page = await request<T[]>("GET", `${path}?offset=${found.length}&limit=${PAGE}`);
    found.push(...page);
    if (page.length < PAGE) return found;
  }
}

/** By report time, the oldest first */
export const listReports = () => all<Report>("/events");

export const showReport = (id: number) => request<ReportDetail>("GET", `/events/${id}`);

/** By name */
export const listAllCompanies = async () => (await all<CompanyListed>("/companies")).sort(byName);

/** Newest first */
export const listAllRuns = (kind: SubjectKind, id: number) => all<EventRun>(runsOf(kind, id));

/** Newest first, with everything that was corrected later */
export const listResults = (event: number) => request<Result[]>("GET", `/events/${event}/results`);

export const addCompany = (body: NewCompany) => request<Company>("POST", "/companies", { body });

export const addReport = (company: number, body: NewReport) =>
  request<EarningsEvent>("POST", `/companies/${company}/events`, { body });

/** Send only what is to change: a field that is sent stops following the source. */
export const changeReport = (event: number, body: ReportChange) =>
  request<EarningsEvent>("PATCH", `/events/${event}`, { body });

export const addResult = (event: number, body: NewResult) =>
  request<Result>("POST", `/events/${event}/results`, { body });

export const listSources = () => request<Source[]>("GET", "/sources");

export const collect = (company: number) =>
  request<Collected[]>("POST", `/companies/${company}/collect`, { patience: COLLECTING });
