import type { components } from "./schema";

type Schemas = components["schemas"];

export type Company = Schemas["CompanyOut"];
/** With whether its share can be asked about now */
export type CompanyListed = Schemas["CompanyListed"];
export type EarningsEvent = Schemas["EventOut"];
/** One with the word for where it stands */
export type Report = Schemas["EventListed"];
/** With what the calendar source says against its report time */
export type ReportDetail = Schemas["EventDetailOut"];
export type EventState = Schemas["EventState"];
export type Role = Schemas["Role"];
export type AgentState = Schemas["AgentState"];
export type Agent = Schemas["LineupAgentIn"];
export type ClaudeTeam = Schemas["ClaudeTeamOut"];
export type Lineup = Schemas["LineupOut"];
/** A stored document that a run does not get */
export type LeftOutDocument = Schemas["LeftOutDocument"];
export type NewDocument = Schemas["DocumentIn"];
export type RunDocument = Schemas["DocumentOut"];
export type RunAgent = Schemas["RunAgentOut"];
/** What an agent found, with the document it comes from */
export type RunClaim = Schemas["ClaimOut"];
/** How the wording of a report differs from the one before it */
export type Change = Schemas["ChangeOut"];
export type RunStatus = Schemas["RunStatus"];
export type EventRun = Schemas["EventRunOut"];
export type Budget = Schemas["BudgetOut"];
export type ChatAnswer = Schemas["ChatOut"];
export type ChatDraft = Schemas["Draft"];
/** The kind of question, the company and how far ahead */
export type ChatAbout = Schemas["AboutChat"];
export type DocumentSize = Schemas["DocumentSizeIn"];
/** Which stored documents a run without its own would read now */
export type Reading = NonNullable<ChatAnswer["reading"]>;
export type Estimate = ChatAnswer["estimate"];
export type Question = Schemas["Question"];
/** What a run is about: a report, or a question about the share price */
export type SubjectKind = Schemas["SubjectKind"];

/** Will the share close above a level on a day? It never changes. */
export type PriceQuestion = Schemas["PriceQuestionOut"];
/** One version beside everybody else who answered the same */
export type BesideAll = Schemas["BesideAllOut"];
export type Beside = Schemas["BesideOut"];
/** What our agents, Polymarket and one model alone said about one question */
export type WhoSaysWhat = Schemas["WhoSaysWhatOut"];
export type Voice = Schemas["Voice"];
export type AskedClose = Schemas["AskedCloseOut"];
export type PriceState = Schemas["PriceState"];
/** What a question would say if it were asked now */
export type PriceTerms = Schemas["PriceTermsOut"];
/** What can be chosen about a question. Everything else comes from the service. */
export type PriceWish = { horizon: Horizon; level?: string } | { day: string; level: string };
/** Why a question cannot be asked, with a fixed word in `code` */
export type Refused = Schemas["AskRefusedOut"];
export type Refusal = Schemas["Refusal"];
/** The close of the day that was asked about. The highest number counts. */
export type PriceResult = Schemas["PriceResultOut"];
export type Recheck = Schemas["RecheckOut"];
/** One that Polymarket asks as well, without its price */
export type MarketQuestion = Schemas["MarketQuestionOut"];
export type RunCost = Schemas["RunCostOut"];
export type Horizon = Schemas["Horizon"];
export type LevelKind = Schemas["LevelKind"];

export type Country = Schemas["Country"];
export type EpsBasis = Schemas["EpsBasis"];
/** What really happened. Never changed: a correction is another one with a higher number. */
export type Result = Schemas["ResultOut"];
export type NewResult = Schemas["EpsResultIn"] | Schemas["IndexResultIn"];
export type NewCompany = Schemas["CompanyIn"];
export type NewReport = Schemas["EventIn"];
export type ReportChange = Schemas["EventPatch"];
export type Source = Schemas["SourceOut"];
export type Collected = Schemas["CollectedOut"];

/** What an outside market thought of the same question right after the lock */
export type Market = Schemas["MarketOut"];

/** Without its statement: that holds the salt, which stays private until the report. */
export type Forecast = Omit<Schemas["ForecastOut"], "statement">;
export type Call = Schemas["Call"];
export type Run = Omit<Schemas["RunOut"], "forecasts"> & { forecasts: Forecast[] };

/** Scored forecasts without anything to compare them with, by reason */
export type WithoutBaseRate = Schemas["WithoutBaseRateOut"];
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

/** Why one forecast turned out as it did, written by one agent after the result */
export type LookBack = Schemas["LookBackOut"];
/** All that is known about that for one forecast, and what is going on */
export type LookBacks = Schemas["ForecastLookBacksOut"];
export type LookBackCost = Schemas["LookBackCostOut"];
export type LookBackRefusal = Schemas["LookBackRefusalOut"];
export type LookBackSwitch = Schemas["SwitchOut"];
/** What the wrong calls have in common, over all questions and versions */
export type InCommon = Schemas["InCommonOut"];
export type Causes = Schemas["CausesOut"];
export type WrongCall = Schemas["WrongCallOut"];
export type Idea = Schemas["IdeaOfCallOut"];
export type IdeaDecision = Schemas["IdeaDecision"];
/** What became of testing a new version of a team */
export type VersionDecision = Schemas["VersionDecision"];
/** Where a new version of a team comes from, with every instruction that the owner gave it */
export type MadeFrom = Schemas["MadeFromOut"];
export type NewVersion = Schemas["NewVersionIn"];
/** The other team of a test, for a question that one of the two has answered */
export type OtherVersion = Schemas["OtherVersionOut"];
export type IdeaTests = Schemas["IdeaTestsOut"];
export type IdeaTest = Schemas["IdeaTestOut"];

/** Forecasts of one kind that start without a press: the switch, the plan and the diary */
export type ByItself = Schemas["ForecastsByItselfOut"];
export type ByItselfCost = Schemas["ForecastsCostOut"];
export type Planned = Schemas["PlannedOut"];
export type DiaryEntry = Schemas["DiaryOut"];
export type NotStarted = Schemas["NotStarted"] | Schemas["Unnoted"];
