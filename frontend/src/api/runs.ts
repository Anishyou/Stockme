import { request } from "./request";
import type { components } from "./schema";
import type {
  Agent,
  ClaudeTeam,
  EarningsEvent,
  EventRun,
  Forecast,
  Lineup,
  NewDocument,
  OtherVersion,
  Run,
  SubjectKind,
} from "./types";

type RunAnswer = components["schemas"]["RunOut"];

/** Drops each statement, so that no part of the page can show it by mistake. */
function withoutStatements(run: RunAnswer): Run {
  return {
    ...run,
    forecasts: run.forecasts.map((forecast) => {
      const open: Forecast & { statement?: string } = { ...forecast };
      delete open.statement;
      return open;
    }),
  };
}

export const listEvents = (upcoming: boolean) =>
  request<EarningsEvent[]>("GET", `/events?upcoming=${String(upcoming)}&limit=500`);

/** What can stand before the colon of a model */
export const listProviders = () => request<string[]>("GET", "/providers");

/** Those whose models can be asked, since their key is there or they need none */
export const listConnected = () => request<string[]>("GET", "/providers/connected");

/** Whether Claude can be asked, and which of its models a team usually has */
export const showClaudeTeam = () => request<ClaudeTeam>("GET", "/claude-team");

/** Reports and price questions share their numbers, but not their addresses. */
export const runsOf = (kind: SubjectKind, id: number) =>
  `/${kind === "price" ? "price-questions" : "events"}/${id}/runs`;

/** Newest first */
export const listRuns = (kind: SubjectKind, id: number) =>
  request<EventRun[]>("GET", `${runsOf(kind, id)}?limit=100`);

export const showRun = async (id: number, signal?: AbortSignal) =>
  withoutStatements(await request<RunAnswer>("GET", `/runs/${id}`, signal ? { signal } : {}));

/** Who could answer the same question for a test of an idea, and what that would cost */
export const listOtherVersions = (run: number) =>
  request<OtherVersion[]>("GET", `/runs/${run}/other-versions`);

export const cancelRun = async (id: number) =>
  withoutStatements(await request<RunAnswer>("POST", `/runs/${id}/cancel`));

/** If the same agents were saved before, the service gives that lineup back, with its old name. */
export const saveLineup = (name: string, agents: Agent[]) =>
  request<Lineup>("POST", "/lineups", { body: { name, agents } });

export const listLineups = () => request<Lineup[]>("GET", "/lineups?limit=500");

export async function startRun(
  kind: SubjectKind,
  id: number,
  lineup: number,
  /** Added by hand, or those that another run has read. Without any, it gets the stored ones. */
  documents: NewDocument[] | { ofRun: number },
  /** It costs money and will not be scored, and the user wants it all the same. */
  unscored: boolean,
): Promise<Run> {
  const run = await request<RunAnswer>(
    "POST",
    runsOf(kind, id),
    // An empty list is refused. Without one, the run gets the stored documents.
    {
      body: {
        lineup_id: lineup,
        ...("ofRun" in documents
          ? { documents_of_run: documents.ofRun }
          : documents.length > 0 && { documents }),
        ...(unscored && { confirm_unscored: true }),
      },
    },
  );
  return withoutStatements(run);
}
