import type { components } from "./schema";

type Schemas = components["schemas"];

export type Company = Schemas["CompanyOut"];
export type EarningsEvent = Schemas["EventOut"];
export type Role = Schemas["Role"];
export type AgentState = Schemas["AgentState"];
export type Agent = Schemas["LineupAgentIn"];
export type Lineup = Schemas["LineupOut"];
export type NewDocument = Schemas["DocumentIn"];
export type RunDocument = Schemas["DocumentOut"];
export type RunAgent = Schemas["RunAgentOut"];
export type RunStatus = Schemas["RunStatus"];
export type EventRun = Schemas["EventRunOut"];
export type Budget = Schemas["BudgetOut"];
export type ChatAnswer = Schemas["ChatOut"];
export type ChatDraft = Schemas["Draft"];
export type DocumentSize = Schemas["DocumentSizeIn"];
export type Estimate = Schemas["EstimateOut"];
export type Question = Schemas["Question"];

/** Without its statement: that holds the salt, which stays private until the report. */
export type Forecast = Omit<Schemas["ForecastOut"], "statement">;
export type Run = Omit<Schemas["RunOut"], "forecasts"> & { forecasts: Forecast[] };
