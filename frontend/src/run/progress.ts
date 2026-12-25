import type { Role, Run, RunAgent } from "../api/types";
import { chanceText, usd } from "../lib/decimal";
import { count, sentence } from "../lib/words";
import type { Tone } from "../ui/State";
import { changesOf } from "./changes";
import { ANALYSTS, DEBATERS, agentsOf, isFake } from "./lineup";
import { chanceOf } from "./question";

/** Where a run stands. "ready" is a draft that has not started. */
export type Stage = "ready" | "read" | "argue" | "judge" | "locked" | "stopped";

const all = (run: Run, roles: readonly Role[]) =>
  run.agents.filter((agent) => roles.includes(agent.role));

const finished = (agents: RunAgent[]) => agents.every((agent) => agent.state === "done");

export function stageOf(run: Run | null): Stage {
  if (!run) return "ready";
  if (run.status === "done") return "locked";
  if (run.status !== "running") return "stopped";
  if (!finished(all(run, ANALYSTS))) return "read";
  if (!finished(all(run, DEBATERS))) return "argue";
  return "judge";
}

export interface GroupState {
  busy: boolean;
  done: boolean;
  text: string;
}

/** The service did not ask these, because there was nothing for them to do. */
const wasSkipped = ({ state, calls, reason }: RunAgent) =>
  state === "done" && calls === 0 && reason !== null;

const WORKING: Record<Role, string> = {
  filings: "Reading",
  news: "Reading",
  numbers: "Reading",
  changes: "Reading",
  bull: "Arguing",
  bear: "Arguing",
  judge: "Judging",
};

/** One word for a whole group, however many agents it has. */
export function groupState(agents: RunAgent[]): GroupState {
  const having = (state: RunAgent["state"]) => agents.filter((a) => a.state === state).length;
  const [first] = agents;
  if (!first) return { busy: false, done: false, text: "Left out" };
  const done = having("done");
  if (done === agents.length) {
    return { busy: false, done: true, text: agents.every(wasSkipped) ? "Skipped" : "Done" };
  }
  if (having("failed") > 0) return { busy: false, done: false, text: "Failed" };
  if (having("stopped") > 0) return { busy: false, done: false, text: "Stopped" };
  const busy = having("working") > 0 || done > 0;
  const word = busy ? WORKING[first.role] : "Waiting";
  return {
    busy,
    done: false,
    text: agents.length > 1 && busy ? `${done} of ${agents.length} done` : word,
  };
}

export const claimsOf = (agents: RunAgent[]) => agents.flatMap((agent) => agent.claims);

/** How a group looks at a glance. Null as long as there is nothing to tell. */
export function toneOf(agents: RunAgent[] | null): Tone | null {
  if (!agents || agents.length === 0 || agents.every(wasSkipped)) return null;
  const { busy, done } = groupState(agents);
  if (done) return "good";
  if (busy) return "on";
  return agents.some(({ state }) => state === "failed") ? "bad" : null;
}

/** "6 claims from 2 documents" */
export function claimsText(agents: RunAgent[]): string {
  const claims = claimsOf(agents);
  if (agents[0]?.role === "changes") return changesText(agents);
  if (claims.length === 0) return "Found nothing it could back with a source";
  const sources = new Set(claims.map((claim) => claim.document)).size;
  return `${count(claims.length, "claim")} from ${count(sources, "document")}`;
}

function changesText(agents: RunAgent[]): string {
  const size = changesOf(agents).length;
  if (size > 0) return `${count(size, "change")} found`;
  if (agents.some((agent) => agent.reason)) return "Had nothing to compare";
  const dropped = droppedBy(agents);
  if (dropped === 0) return "Found no change";
  return dropped === 1 ? "1 change, not confirmed" : `${dropped} changes, none could be confirmed`;
}

export const droppedBy = (agents: RunAgent[]) =>
  agents.reduce((sum, agent) => sum + agent.claims_dropped, 0);

/**
 * Why plain code takes a change out. The run stores only how many there were, so this names every
 * reason: a quote of under three words, one that is invented or cuts a word or a number, and two
 * quotes without a change between them.
 */
export const NOT_BORNE_OUT =
  "a quote is too short or not there word for word and number for number, or the other report says the same";

/** What plain code took out of the answers of these agents. Null if that was nothing. */
export function leftOutText(agents: RunAgent[]): string | null {
  const size = droppedBy(agents);
  if (size === 0) return null;
  if (agents[0]?.role !== "changes") {
    return `${count(size, "claim")} left out, because no source was named.`;
  }
  const more = changesOf(agents).length > 0 ? "more " : "";
  return size === 1
    ? `1 ${more}change is not shown, because the reports do not bear it out: ${NOT_BORNE_OUT}.`
    : `${size} ${more}changes are not shown, because the reports do not bear them out: ${NOT_BORNE_OUT}.`;
}

export interface Note {
  id: string;
  text: string;
}

/** What the chat says about a run. Worked out from the run, so it is the same after a reload. */
export function narrate(run: Run, revealed: boolean, index: string): Note[] {
  const notes: Note[] = [];
  const say = (what: string, text: string) => notes.push({ id: `run-${run.id}-${what}`, text });
  const analysts = all(run, ANALYSTS);
  const debaters = all(run, DEBATERS);
  const judges = agentsOf(run.agents, "judge");
  const begun = (agents: RunAgent[]) =>
    agents.some((agent) => agent.state === "working" || agent.state === "done");
  const running = run.status === "running";

  if (analysts.length > 0) say("read", "The analysts are reading.");
  if (begun(debaters) || (running && finished(analysts) && debaters.length > 0)) {
    const claims = claimsOf(analysts).length;
    const found = claims > 0 ? `${count(claims, "claim")}, each with a source. ` : "";
    say("argue", `${found}Now the argument.`);
  }
  if (begun(judges) || (running && finished(analysts) && finished(debaters))) {
    say(
      "judge",
      judges.length === 1
        ? "The judge is weighing it up."
        : `${count(judges.length, "judge")} answer now, each alone.`,
    );
  }
  const [forecast] = run.forecasts;
  if (run.status === "done" && forecast && revealed) {
    const chance = chanceOf(forecast.question, index, run.price_question ?? null);
    // It stays in the chat when the next draft has real agents, so it says by itself what it is.
    const fakes = run.agents.filter((agent) => isFake(agent.model)).length;
    const test = fakes === 0 ? "" : ` This was a test: fake agents made up ${fakes === run.agents.length ? "every answer" : "some of the answers"}.`;
    say("lock", `Locked: ${chanceText(forecast.median)} ${chance}. Nothing can change it now.${test}`);
  }
  // Calls that were cut off are booked at their ceiling, since nobody says what they cost.
  const cost = `It cost ${Number(run.spent_usd) > 0 ? "at most " : ""}${usd(run.spent_usd)}.`;
  if (run.status === "failed") {
    const why = sentence(run.error ?? "No reason was recorded");
    say("end", `The run failed, so there is no forecast. ${why} ${cost}`);
  }
  if (run.status === "cancelled") say("end", `You cancelled the run. ${cost}`);
  return notes;
}
