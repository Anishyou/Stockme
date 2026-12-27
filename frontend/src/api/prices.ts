import { all } from "./reports";
import { ApiError, request } from "./request";
import type {
  Agent,
  DocumentSize,
  MarketQuestion,
  PriceQuestion,
  PriceResult,
  PriceTerms,
  PriceWish,
  Recheck,
  Refused,
  RunCost,
} from "./types";

/** By the day that they are about, the earliest first */
export const listPriceQuestions = () => all<PriceQuestion>("/price-questions");

export const showPriceQuestion = (id: number) =>
  request<PriceQuestion>("GET", `/price-questions/${id}`);

const aboutPrices = (company: number) => `/companies/${company}/price-questions`;

/** Where the answer says what a question would be. Nothing is stored. */
export const previewPath = (company: number, wish: PriceWish) =>
  `${aboutPrices(company)}/preview?${new URLSearchParams(wish).toString()}`;

export const preview = (path: string) => request<PriceTerms>("GET", path);

/** With the terms that somebody has seen. If they are out of date, nothing is stored. */
export const askPrice = (company: number, wish: PriceWish, seen: PriceTerms) =>
  request<PriceQuestion>("POST", aboutPrices(company), { body: { ...wish, seen } });

/** What the service says beside its sentence if it refuses a question */
export function refusedOf(error: unknown): Refused | null {
  const body = error instanceof ApiError ? error.body : null;
  return typeof body === "object" && body && "code" in body ? (body as Refused) : null;
}

/** What Polymarket asks about closes of this share. It never comes with a price. */
export const listMarketQuestions = async (company: number) =>
  (await request<{ questions: MarketQuestion[] }>("GET", `/companies/${company}/market-questions`))
    .questions;

export const estimatePriceRun = (
  id: number,
  agents: Agent[],
  documents: DocumentSize[],
  /** A run whose documents these agents would read again, in place of any others */
  documentsOfRun: number | null,
  /** The saved team that these agents are, if they are one */
  team: number | null,
) =>
  request<RunCost>("POST", `/price-questions/${id}/estimate`, {
    body: {
      agents,
      ...(team !== null && { lineup_id: team }),
      ...(documentsOfRun === null ? { documents } : { documents_of_run: documentsOfRun }),
    },
  });

/** The same for a question that nobody has asked yet. It stores nothing. */
export const estimateNewPriceRun = (
  company: number,
  wish: PriceWish,
  agents: Agent[],
  documents: DocumentSize[],
  team: number | null,
) =>
  request<RunCost>("POST", `${aboutPrices(company)}/estimate`, {
    body: { ...wish, agents, documents, ...(team !== null && { lineup_id: team }) },
  });

/** Newest first, with everything that was corrected later */
export const listPriceResults = (id: number) =>
  request<PriceResult[]>("GET", `/price-questions/${id}/results`);

/** Reads the stored close once more. No figure can be sent. */
export const lookAgain = (id: number, reason: string) =>
  request<Recheck>("POST", `/price-questions/${id}/recheck`, { body: { reason } });
