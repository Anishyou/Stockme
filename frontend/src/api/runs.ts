import { request } from "./request";
import type { components } from "./schema";
import type {
  Agent,
  Company,
  EarningsEvent,
  EventRun,
  Forecast,
  LeftOutDocument,
  Lineup,
  NewDocument,
  Run,
} from "./types";

type RunAnswer = components["schemas"]["RunOut"];
type StartAnswer = components["schemas"]["RunStarted"];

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

export const listCompanies = () => request<Company[]>("GET", "/companies?limit=500");

/** Newest first */
export const listRuns = (event: number) =>
  request<EventRun[]>("GET", `/events/${event}/runs?limit=100`);

export const showRun = async (id: number, signal?: AbortSignal) =>
  withoutStatements(await request<RunAnswer>("GET", `/runs/${id}`, signal ? { signal } : {}));

export const cancelRun = async (id: number) =>
  withoutStatements(await request<RunAnswer>("POST", `/runs/${id}/cancel`));

const sameAgents = (a: Agent[], b: Agent[]) =>
  a.length === b.length &&
  a.every((agent, i) => agent.role === b[i]?.role && agent.model === b[i].model);

/**
 * Saves the lineup, or finds it if it was saved before. The Lab compares lineups by their
 * id, so the same agents should not get a new one each time.
 */
async function saveLineup(name: string, agents: Agent[]): Promise<Lineup> {
  const saved = await listLineups();
  return (
    saved.find((lineup) => sameAgents(lineup.agents, agents)) ??
    (await request<Lineup>("POST", "/lineups", { body: { name, agents } }))
  );
}

export const listLineups = () => request<Lineup[]>("GET", "/lineups?limit=500");

export interface Started {
  run: Run;
  /** Stored documents that this run does not get */
  leftOut: LeftOutDocument[];
}

export async function startRun(
  eventId: number,
  name: string,
  agents: Agent[],
  documents: NewDocument[],
): Promise<Started> {
  const lineup = await saveLineup(name, agents);
  const { left_out: leftOut, ...run } = await request<StartAnswer>(
    "POST",
    `/events/${eventId}/runs`,
    // An empty list is refused. Without one, the run gets the stored documents.
    { body: { lineup_id: lineup.id, ...(documents.length > 0 && { documents }) } },
  );
  return { run: withoutStatements(run), leftOut };
}
