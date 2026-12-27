import { request } from "./request";
import type {
  InCommon,
  IdeaDecision,
  Lineup,
  LookBack,
  LookBackCost,
  LookBacks,
  LookBackSwitch,
  NewVersion,
} from "./types";

const ROOT = "/looking-back";

const priced = (path: string, model: string) =>
  request<LookBackCost>("GET", `${path}?${new URLSearchParams({ model }).toString()}`);

/** For every forecast about a report or a price question, whose numbers never overlap */
export const listLookBacks = (subject: number) => request<LookBacks[]>("GET", `${ROOT}/subjects/${subject}`);

export const costOfLookBack = (forecast: number, model: string) =>
  priced(`${ROOT}/forecasts/${forecast}/cost`, model);

/** It does not start if it can cost more by now than what was shown. */
export const startLookBack = (forecast: number, model: string, at_most_usd: string) =>
  request<LookBack>("POST", `${ROOT}/forecasts/${forecast}`, { body: { model, at_most_usd } });

export const showSwitch = () => request<LookBackSwitch>("GET", `${ROOT}/switch`);

/** Roughly, because it is not known yet what there will be to read */
export const costOfEach = (model: string) => priced(`${ROOT}/switch/cost`, model);

/** On, with what one may cost at most. It is refused if one can cost more by now. */
export const switchOn = (model: string, at_most_usd: string) =>
  request<LookBackSwitch>("PUT", `${ROOT}/switch`, { body: { is_on: true, model, at_most_usd } });

export const switchOff = (model: string) =>
  request<LookBackSwitch>("PUT", `${ROOT}/switch`, { body: { is_on: false, model } });

export const showInCommon = () => request<InCommon>("GET", `${ROOT}/in-common`);

export const decide = (lookBack: number, decision: IdeaDecision) =>
  request("PUT", `${ROOT}/ideas/${lookBack}`, { body: { decision } });

/** Makes a new team of it. The same twice gives the first one back. */
export const saveVersion = (lookBack: number, version: NewVersion) =>
  request<Lineup>("POST", `${ROOT}/ideas/${lookBack}/version`, { body: version });
