import { useEffect, useSyncExternalStore } from "react";
import type { Agent, NewDocument } from "../api/types";
import { webAddress } from "../lib/webAddress";
import { addressOf, readAddress, type Place } from "./address";
import { ROLES } from "./lineup";

/**
 * Keeps what is on the Ask page for this tab: over a reload and while another page is on. It is
 * the storage of the tab and not of the browser, so that two tabs never change each other's team.
 *
 * It can be full, switched off, or hold something that an older version has written. Nothing here
 * throws, and whatever is not as it should be counts as not there.
 */
const DRAFT = "stockme:draft:1";
/** Each document stands alone, so that one without room does not take the others with it. */
const PAPER = "stockme:paper:1:";

/** What was added by hand for one thing to forecast */
export interface Added {
  company: number;
  documents: NewDocument[];
  /** A run has read them, so they were not added to the draft that comes after it. */
  isRead: boolean;
}

export type Papers = Record<string, Added>;

export interface Kept {
  place: Place;
  /** Null for the usual team */
  team: Agent[] | null;
  /** The saved team that these agents are. Whether it is still there, only the service knows. */
  number: number | null;
  /** The agents that Claude took the place of */
  before: Agent[] | null;
  papers: Papers;
}

/**
 * As it is stored. One model alone is made for one question beside a team, so it has a place of its
 * own and never takes that of the draft.
 */
interface Stored {
  /** Null if there is no draft but the documents */
  address: string | null;
  team: unknown;
  number: unknown;
  before: unknown;
  alone: { address: string; team: unknown } | null;
  papers: unknown;
}

/** The API takes no more in a draft, and no more documents in a run. */
const MOST_AGENTS = 1000;
const MOST_DOCUMENTS = 100;

function attempt<T>(act: () => T, otherwise: T): T {
  try {
    return act();
  } catch {
    return otherwise;
  }
}

const read = (key: string): unknown =>
  attempt(() => JSON.parse(window.sessionStorage.getItem(key) ?? "null") as unknown, null);

const write = (key: string, value: unknown) =>
  attempt(() => {
    window.sessionStorage.setItem(key, JSON.stringify(value));
    return true;
  }, false);

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isAgent = (value: unknown): value is Agent =>
  isObject(value) &&
  ROLES.some((role) => role === value.role) &&
  typeof value.model === "string" &&
  /^[a-z0-9]+:\S+$/.test(value.model);

function teamOf(value: unknown): Agent[] | null {
  if (!Array.isArray(value) || value.length > MOST_AGENTS || !value.every(isAgent)) return null;
  const team = value.map(({ role, model }) => ({ role, model }));
  return team.some(({ role }) => role === "judge") ? team : null;
}

/** Without its agents, a number says nothing. */
function savedOf({ team: agents, number }: Stored): Pick<Kept, "team" | "number"> {
  const team = teamOf(agents);
  return { team, number: team && typeof number === "number" && number > 0 && Number.isInteger(number) ? number : null };
}

function documentOf(value: unknown): NewDocument | null {
  if (!isObject(value)) return null;
  const { title, url, published_at, text } = value;
  return typeof title === "string" &&
    title !== "" &&
    typeof url === "string" &&
    webAddress(url) !== null &&
    typeof published_at === "string" &&
    !Number.isNaN(Date.parse(published_at)) &&
    typeof text === "string" &&
    text !== ""
    ? { title, url, published_at, text }
    : null;
}

/** Under which name a document is stored. The same one is written only once. */
const names = new WeakMap<NewDocument, string>();
let made = 0;
const newName = () => `${Date.now().toString(36)}-${++made}`;

function papersOf(value: unknown): Papers {
  if (!isObject(value)) return {};
  // One document can stand in two lists, and stays one.
  const known = new Map<string, NewDocument | null>();
  const find = (name: unknown) => {
    if (typeof name !== "string") return [];
    const document = known.get(name) ?? documentOf(read(PAPER + name));
    known.set(name, document);
    if (document) names.set(document, name);
    return document ?? [];
  };
  const all: Papers = {};
  for (const [subject, one] of Object.entries(value)) {
    if (!isObject(one) || typeof one.company !== "number" || !Array.isArray(one.names)) continue;
    const documents = one.names.slice(0, MOST_DOCUMENTS).flatMap(find);
    if (documents.length > 0) all[subject] = { company: one.company, documents, isRead: one.isRead === true };
  }
  return all;
}

function load(): Stored {
  const value = read(DRAFT);
  if (!isObject(value)) return { address: null, team: null, number: null, before: null, alone: null, papers: null };
  const { address, team, number, before, alone, papers } = value;
  return {
    address: typeof address === "string" ? address : null,
    team,
    number,
    before,
    alone: isObject(alone) && typeof alone.address === "string" ? { address: alone.address, team: alone.team } : null,
    papers,
  };
}

const plainAddress = (place: Place) => addressOf({ ...place, run: null });

/**
 * What the page begins with. An address that names something counts more than what was kept. One
 * model alone is only there again where it was made for.
 */
export function beginDraft(): Kept {
  const named = readAddress();
  const kept = load();
  const isAnywhere = window.location.search === "" && kept.address !== null;
  // Read as an address is, since anything can stand in there.
  const place = isAnywhere ? { ...readAddress(kept.address ?? ""), alone: false, run: null } : named;
  const papers = papersOf(kept.papers);
  if (!place.alone) return { place, ...savedOf(kept), before: teamOf(kept.before), papers };
  const own = kept.alone?.address === plainAddress(place) ? teamOf(kept.alone.team) : null;
  return { place, team: own?.length === 1 ? own : null, number: null, before: null, papers };
}

/** The team of the draft that waits while the page is about one model alone */
export const waitingTeam = () => savedOf(load());

const stored = () =>
  attempt(
    () =>
      Array.from({ length: window.sessionStorage.length }, (_, i) => window.sessionStorage.key(i))
        .filter((key) => key?.startsWith(PAPER))
        .map((key) => key?.slice(PAPER.length) ?? ""),
    [],
  );

const forget = (key: string) => {
  attempt(() => {
    window.sessionStorage.removeItem(key);
  }, undefined);
};

/** What a reload would lose, because it cannot be stored */
interface Lost {
  team: boolean;
  documents: NewDocument[];
}

const NOTHING: Lost = { team: false, documents: [] };
let lost = NOTHING;
const listeners = new Set<() => void>();

function setLost(next: Lost) {
  const isSame =
    next.team === lost.team &&
    next.documents.length === lost.documents.length &&
    next.documents.every((document) => lost.documents.includes(document));
  if (isSame) return;
  lost = next;
  for (const tell of listeners) tell();
}

function follow(tell: () => void) {
  listeners.add(tell);
  return () => {
    listeners.delete(tell);
  };
}

/** Keeps this draft as long as it is on. Gives back what a reload would lose. */
export function useKeptDraft({ place, team, number, before, papers }: Kept, isOn: boolean): Lost {
  useEffect(() => {
    if (isOn) keepDraft({ place, team, number, before, papers });
  }, [isOn, place, team, number, before, papers]);
  return useSyncExternalStore(follow, () => lost);
}

function keepDraft({ place, team, number, before, papers }: Kept) {
  const old = load();
  const address = plainAddress(place);
  const next = place.alone
    ? { ...old, alone: team ? { address, team } : old.alone }
    : { ...old, address: team || address !== "/" ? address : null, team, number, before };
  const without = store(next, papers);
  setLost({ ...without, team: without.team && team !== null });
}

/** Writes all of it, and gives back what there was no room for. */
function store(draft: Omit<Stored, "papers">, papers: Papers): Lost {
  const all = new Map<string, NewDocument>();
  const listed: Record<string, { company: number; names: string[]; isRead: boolean }> = {};
  for (const [subject, { company, documents, isRead }] of Object.entries(papers)) {
    if (documents.length === 0) continue;
    const own = documents.map((document) => {
      const name = names.get(document) ?? newName();
      names.set(document, name);
      all.set(name, document);
      return name;
    });
    listed[subject] = { company, names: own, isRead };
  }
  const there = new Set(stored());
  // First what makes room, then the little that says what belongs together, then the documents.
  for (const name of there) if (!all.has(name)) forget(PAPER + name);
  if (draft.address === null && draft.alone === null && all.size === 0) {
    forget(DRAFT);
    return NOTHING;
  }
  const isWritten = write(DRAFT, { ...draft, papers: listed });
  // An older one that comes back without a word would be worse than none.
  if (!isWritten) forget(DRAFT);
  const documents = [...all]
    .filter(([name, document]) => !isWritten || !(there.has(name) || write(PAPER + name, document)))
    .map(([, document]) => document);
  return { team: !isWritten, documents };
}

/**
 * Forgets the draft that a run was started from. What is left are the documents of other questions,
 * and the draft that waits if one model alone was asked.
 */
export function forgetStarted(place: Place, others: Papers) {
  const old = load();
  store(
    place.alone ? { ...old, alone: null } : { ...old, address: null, team: null, number: null, before: null },
    others,
  );
  setLost(NOTHING);
}

export function forgetDraft() {
  setLost(NOTHING);
  forget(DRAFT);
  for (const name of stored()) forget(PAPER + name);
}
