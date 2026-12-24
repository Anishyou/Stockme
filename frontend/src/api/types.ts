import type { components } from "./schema";

type Schemas = components["schemas"];

export type Company = Schemas["CompanyOut"];
export type EarningsEvent = Schemas["EventOut"];
export type Role = Schemas["Role"];
export type AgentState = Schemas["AgentState"];
export type Agent = Schemas["LineupAgentIn"];
export type Lineup = Schemas["LineupOut"];
/** A stored document that is too long for a run */
export type LeftOutDocument = Schemas["LeftOutDocument"];
export type NewDocument = Schemas["DocumentIn"];
export type RunDocument = Schemas["DocumentOut"];
export type RunAgent = Schemas["RunAgentOut"];
export type RunStatus = Schemas["RunStatus"];
export type EventRun = Schemas["EventRunOut"];
export type Budget = Schemas["BudgetOut"];
export type ChatAnswer = Schemas["ChatOut"];
export type ChatDraft = Schemas["Draft"];
export type DocumentSize = Schemas["DocumentSizeIn"];
/** Which stored documents a run without its own would read now */
export type Reading = NonNullable<ChatAnswer["reading"]>;
export type Estimate = ChatAnswer["estimate"];
export type Question = Schemas["Question"];

/** What an outside market thought of the same question right after the lock */
export type Market = Schemas["MarketOut"];

/** Without its statement: that holds the salt, which stays private until the report. */
export type Forecast = Omit<Schemas["ForecastOut"], "statement">;
export type Run = Omit<Schemas["RunOut"], "forecasts"> & { forecasts: Forecast[] };

export type Scoreboard = Schemas["ScoreboardOut"];
/** A version is a lineup together with the prompts its runs used. */
export type ScoredVersion = Schemas["ScoreboardRowOut"];
export type LeftOut = Schemas["LeftOutOut"];
export type Comparison = Schemas["ComparisonOut"];
export type Duel = Schemas["DuelOut"];
export type Interval = Schemas["IntervalOut"];
export type Calibration = Schemas["CalibrationOut"];
export type Leaderboard = Schemas["LeaderboardOut"];
export type LeaderboardEntry = Schemas["LeaderboardEntryOut"];
