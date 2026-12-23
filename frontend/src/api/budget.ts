import { request } from "./request";
import type { Budget } from "./types";

export const showBudget = () => request<Budget>("GET", "/budget");

export const setBudget = (limit: string) =>
  request<Budget>("PUT", "/budget", { body: { limit_usd: limit } });
