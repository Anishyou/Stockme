import { listAllRuns, listResults, showReport } from "../api/reports";
import { showRun } from "../api/runs";
import type { EventRun, Forecast, Question, ReportDetail, Result, Run } from "../api/types";
import { isFake } from "../run/lineup";

/** A locked forecast with the run that made it */
export interface Counting {
  run: Run;
  forecast: Forecast;
}

/** What one version, a lineup with its prompts, said about a report or a price question. */
export interface Version {
  /** As the Lab names it, such as "12:1" */
  key: string;
  /** For people. The prompts are only in it if the same lineup had others as well. */
  label: string;
  /** What the lineup was called when it was saved */
  name: string;
  /** Some of its agents make their answers up, so it is a test */
  fake: boolean;
  /** One model alone: a single judge and nobody else, without an instruction of the owner */
  alone: boolean;
  /** Its forecast that counts, for each question. The API says which one that is. */
  counting: Partial<Record<Question, Counting>>;
  /** The run whose arguments the page shows */
  run: Run;
}

export interface Loaded {
  event: ReportDetail;
  /** Newest first */
  runs: EventRun[];
  /** Newest first, corrected ones as well */
  results: Result[];
  /** In the order in which they first locked */
  versions: Version[];
}

/** "Team 12", and its prompts only if that alone would name two versions. */
export function labelOf(run: EventRun, runs: EventRun[]): string {
  const same = runs.filter((other) => other.lineup_id === run.lineup_id);
  const prompts = new Set(same.flatMap((other) => other.prompt_version ?? []));
  return prompts.size > 1 && run.prompt_version !== null
    ? `Team ${run.lineup_id} with prompts ${run.prompt_version}`
    : `Team ${run.lineup_id}`;
}

const byLock = (a: EventRun, b: EventRun) =>
  new Date(a.locked_at ?? 0).getTime() - new Date(b.locked_at ?? 0).getTime() || a.id - b.id;

/** The forecasts for the two questions can come from two runs, see spec 018. */
async function loadVersion(key: string, counted: EventRun[], runs: EventRun[]): Promise<Version | null> {
  const counting: Version["counting"] = {};
  await Promise.all(
    counted.map(async ({ id, counts_for }) => {
      const run = await showRun(id);
      for (const forecast of run.forecasts) {
        if (counts_for.includes(forecast.question)) counting[forecast.question] = { run, forecast };
      }
    }),
  );
  const run = (counting.eps_beat ?? counting.beats_index ?? counting.closes_above)?.run;
  const [first] = counted;
  if (!run || !first) return null;
  return {
    key,
    label: labelOf(first, runs),
    name: first.lineup_name,
    fake: run.agents.some((agent) => isFake(agent.model)),
    alone: run.agents.length === 1 && run.agents[0]?.role === "judge" && !run.made_from,
    counting,
    run,
  };
}

/** In the order in which they first locked. The runs are all about the same thing. */
export async function loadVersions(runs: EventRun[]): Promise<Version[]> {
  const counted = runs.filter((run) => run.counts_for.length > 0).sort(byLock);
  const keys = [...new Set(counted.flatMap((run) => run.version ?? []))];
  const versions = await Promise.all(
    keys.map((key) => loadVersion(key, counted.filter((run) => run.version === key), runs)),
  );
  return versions.filter((version) => version !== null);
}

/** Everything the page of one report shows. */
export async function loadReport(id: number): Promise<Loaded> {
  const [event, runs, results] = await Promise.all([showReport(id), listAllRuns("earnings", id), listResults(id)]);
  return { event, runs, results, versions: await loadVersions(runs) };
}

/** Who said the large number: "We", or its own name if somebody has chosen another version. */
export const nameOf = (shown: Version | null, versions: Version[]) =>
  shown && shown !== choose(versions, null) ? shown.label : "We";

const inTime = ({ counting }: Version) =>
  Object.values(counting).some(({ forecast }) => forecast.locked_in_time);

/**
 * The version on the page: the one that was asked for, or else the first team to lock. It is
 * the one that the API calls our agents, and that the list of questions shows, see spec 034.
 * No number and no result can change which one that is. One model alone only steps in without
 * a team, tests with fake agents only without anything real, and one that locked late last.
 */
export function choose(versions: Version[], wanted: string | null): Version | null {
  const asked = versions.find((version) => version.key === wanted);
  if (asked) return asked;
  const counted = versions.filter(inTime);
  const locked = counted.length > 0 ? counted : versions;
  const real = locked.filter((version) => !version.fake);
  const answered = real.length > 0 ? real : locked;
  return answered.find((version) => !version.alone) ?? answered[0] ?? null;
}
