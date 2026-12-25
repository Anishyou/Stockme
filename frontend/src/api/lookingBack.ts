import { request } from "./request";
import type { InCommon, IdeaDecision, LookBack, LookBackCost, LookBacks, LookBackSwitch } from "./types";

const ROOT = "/looking-back";

const priced = (path: string, model: string) =>
  request<LookBackCost>("GET", `${path}?${new URLSearchParams({ model }).toString()}`);

/** For every forecast about a report or a price question, whose numbers never overlap */
export const listLookBacks = (subject: number) => request<LookBacks[]>("GET", `${ROOT}/subjects/${subject}`);

export const costOfLookBack = (forecast: number, model: string) =>
  priced(`${ROOT}/forecasts/${forecast}/cost`, model);

export const startLookBack = (forecast: number, model: string) =>
  request<LookBack>("POST", `${ROOT}/forecasts/${forecast}`, { body: { model } });

export const showSwitch = () => request<LookBackSwitch>("GET", `${ROOT}/switch`);

/** Roughly, because it is not known yet what there will be to read */
export const costOfEach = (model: string) => priced(`${ROOT}/switch/cost`, model);

export const setSwitch = (is_on: boolean, model: string) =>
  request<LookBackSwitch>("PUT", `${ROOT}/switch`, { body: { is_on, model } });

export const showInCommon = () => request<InCommon>("GET", `${ROOT}/in-common`);

export const decide = (lookBack: number, decision: IdeaDecision) =>
  request("PUT", `${ROOT}/ideas/${lookBack}`, { body: { decision } });
