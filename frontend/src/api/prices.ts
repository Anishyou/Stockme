import { all } from "./reports";
import { request } from "./request";
import type {
  MarketQuestion,
  NewPriceQuestion,
  PriceQuestion,
  PriceResult,
  Recheck,
  RunCost,
} from "./types";

/** By the day that they are about, the earliest first */
export const listPriceQuestions = () => all<PriceQuestion>("/price-questions");

/** Those that can still be forecast */
export const listOpenQuestions = () =>
  request<PriceQuestion[]>("GET", "/price-questions?upcoming=true&limit=500");

export const showPriceQuestion = (id: number) =>
  request<PriceQuestion>("GET", `/price-questions/${id}`);

export const askPrice = (company: number, body: NewPriceQuestion) =>
  request<PriceQuestion>("POST", `/companies/${company}/price-questions`, { body });

/** What Polymarket asks about closes of this share. It never comes with a price. */
export const listMarketQuestions = async (company: number) =>
  (await request<{ questions: MarketQuestion[] }>("GET", `/companies/${company}/market-questions`))
    .questions;

export const estimatePriceRun = (id: number, lineup: number) =>
  request<RunCost>("GET", `/price-questions/${id}/estimate?lineup_id=${lineup}`);

/** Newest first, with everything that was corrected later */
export const listPriceResults = (id: number) =>
  request<PriceResult[]>("GET", `/price-questions/${id}/results`);

/** Reads the stored close once more. No figure can be sent. */
export const lookAgain = (id: number, reason: string) =>
  request<Recheck>("POST", `/price-questions/${id}/recheck`, { body: { reason } });
