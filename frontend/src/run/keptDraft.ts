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

/** Added by hand, for each thing to forecast */
export type Papers = Record<string, NewDocument[]>;

export interface Kept {
  place: Place;
  /** Null for the usual team */
  team: Agent[] | null;
  papers: Papers;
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
  const all: Papers = {};
  for (const [subject, listed] of Object.entries(value)) {
    if (!Array.isArray(listed)) continue;
    const found = listed.slice(0, MOST_DOCUMENTS).flatMap((name: unknown) => {
      const document = typeof name === "string" ? documentOf(read(PAPER + name)) : null;
      if (document) names.set(document, name as string);
      return document ?? [];
    });
    if (found.length > 0) all[subject] = found;
  }
  return all;
}

function load(): Kept | null {
  const value = read(DRAFT);
  if (!isObject(value) || typeof value.address !== "string") return null;
  return {
    // Read as an address is, since anything can stand in there.
    place: { ...readAddress(value.address), run: null },
    team: teamOf(value.team),
    papers: papersOf(value.papers),
  };
}

/**
 * What the page begins with. An address that names something counts more than what was kept. A
 * draft of one model alone was made for one question, so it never becomes the team of another.
 */
export function beginDraft(): Kept {
  const named = readAddress();
  const kept = load();
  if (!kept) return { place: named, team: null, papers: {} };
  const namesNothing = window.location.search === "";
  const place = namesNothing ? kept.place : named;
  const isSame = addressOf(place) === addressOf(kept.place);
  const isForAny = !kept.place.alone && !place.alone;
  return { place, team: isForAny || isSame ? kept.team : null, papers: kept.papers };
}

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

/** The documents of the draft that there was no room for */
let lost: NewDocument[] = [];
const listeners = new Set<() => void>();

function setLost(next: NewDocument[]) {
  if (next.length === lost.length && next.every((document) => lost.includes(document))) return;
  lost = next;
  for (const tell of listeners) tell();
}

function follow(tell: () => void) {
  listeners.add(tell);
  return () => {
    listeners.delete(tell);
  };
}

/** Keeps this draft as long as it is on. Gives back the documents without room. */
export function useKeptDraft({ place, team, papers }: Kept, isOn: boolean): NewDocument[] {
  useEffect(() => {
    if (isOn) keepDraft({ place, team, papers });
  }, [isOn, place, team, papers]);
  return useSyncExternalStore(follow, () => lost);
}

function keepDraft({ place, team, papers }: Kept) {
  const without = new Set<NewDocument>();
  const there = new Set(stored());
  const wanted: Record<string, string[]> = {};
  const all = Object.entries(papers).flatMap(([subject, documents]) => {
    const own = documents.map((document) => {
      const name = names.get(document) ?? newName();
      names.set(document, name);
      return { document, name };
    });
    if (own.length > 0) wanted[subject] = own.map(({ name }) => name);
    return own;
  });
  // First what makes room, then the little that says what belongs together, then the documents.
  const used = new Set(all.map(({ name }) => name));
  for (const name of there) if (!used.has(name)) forget(PAPER + name);
  const isWritten = write(DRAFT, { address: addressOf({ ...place, run: null }), team, papers: wanted });
  for (const { document, name } of all) {
    if (!isWritten || !(there.has(name) || write(PAPER + name, document))) without.add(document);
  }
  setLost([...without]);
}

export function forgetDraft() {
  setLost([]);
  forget(DRAFT);
  for (const name of stored()) forget(PAPER + name);
}
