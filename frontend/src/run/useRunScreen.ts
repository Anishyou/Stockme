import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { showBudget } from "../api/budget";
import { sendChat } from "../api/chat";
import { listSources } from "../api/reports";
import { askPrice, refusedOf } from "../api/prices";
import { ApiError, messageOf } from "../api/request";
import { cancelRun, listRuns, saveLineup, showRun, startRun } from "../api/runs";
import type {
  Agent,
  ChatAbout,
  Company,
  CompanyListed,
  EarningsEvent,
  Horizon,
  Lineup,
  NewDocument,
  Run,
  SubjectKind,
} from "../api/types";
import { useVisits } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { EMPTY, readAddress, writeAddress, type Place } from "./address";
import type { Message } from "./Chat";
import { hurdlesOf, readingOf, repeatOf } from "./hurdle";
import { hasPrices } from "../prices/arrival";
import { problemOf } from "../prices/words";
import {
  beginDraft,
  forgetDraft,
  forgetStarted,
  useKeptDraft,
  waitingTeam,
  type Added,
  type Papers,
} from "./keptDraft";
import { describe, inOrder, isFake, isSame, onModelsOf, plain, setCount } from "./lineup";
import { findLostRun } from "./lostRun";
import { narrate } from "./progress";
import type { Team } from "./TeamChoice";
import { isAlone, useAlone } from "./useAlone";
import { useClaude } from "./useClaude";
import { useDefaultAgents, useDraftCheck } from "./useDraftCheck";
import { useRun } from "./useRun";
import { useSavedTeam } from "./useSavedTeam";
import { useSubject } from "./useSubject";

const HELLO = "hello";
const hello = (example: string | null): Message => ({
  id: HELLO,
  from: "app",
  text: `You can also type it, such as ${example ? `"${example}"` : '"use 9 judges" or "without news"'}. Nothing starts until you press start.`,
});

const TOO_LATE =
  "The team or the question has changed since you asked, so this answer was not used. Ask again if you still want it.";

let messages = 0;
const message = (from: Message["from"], text: string): Message => ({
  id: `message-${++messages}`,
  from,
  text,
});

const NOT_ALONE =
  "This is the usual team again. One model alone was only for the question before.";
const WAITED =
  "This is your team again. One model alone was only for the question before.";
const A_TEAM = "This is a team now and no longer one model alone.";
const READS_ANEW = "So it reads what is stored now, and not only what the agents have read.";
const LOST_TEAM = "The answer got lost before anything was asked, so nothing has started. Press start again.";
const LOST_QUESTION =
  "The answer got lost, so nothing has started. Press start again: no question is stored twice.";
const NEW_TERMS =
  "The question has changed since you looked: a new closing price came in, or time has passed. Nothing was stored or started. Look at it once more, then press start.";
const ASKED_ELSEWHERE =
  "This question has just been asked somewhere else, so nothing has started. Look at it once more, then press start.";

const ALREADY_OVER = "It had already finished.";

const NO_DOCUMENTS: NewDocument[] = [];
/** As many as the API takes */
const MOST_DOCUMENTS = 100;

const allOf = (papers: Papers) => [...new Set(Object.values(papers).flatMap((one) => one.documents))];
const without = (papers: Papers, keys: string[]): Papers =>
  Object.fromEntries(Object.entries(papers).filter(([key]) => !keys.includes(key)));

const text = new TextEncoder();
const sizeOf = (document: NewDocument) => ({
  text_bytes: text.encode(document.text).length,
  title_bytes: text.encode(document.title).length,
});

const draftOf = (event: number | null, agents: Agent[], team: Team | null) => ({
  event_id: event,
  lineup: { name: describe(agents), agents },
  lineup_id: team?.id ?? null,
});

const noLonger = ({ id }: Team) =>
  `With other agents this is no longer team ${id}, so it has no instruction of yours.`;

/**
 * Something that can really be typed now: a share with a price, or else the next report. Null if
 * there is neither.
 */
function exampleOf(
  kind: SubjectKind,
  company: Company | null,
  companies: CompanyListed[] | null,
  ahead: EarningsEvent[] | null,
): string | null {
  const ready = (companies ?? []).filter((one) => one.can_ask_share);
  const share = ready.find((one) => one.id === company?.id) ?? ready[0];
  const next = ahead?.find((one) => one.company.id === company?.id) ?? ahead?.[0];
  if (share && (kind === "price" || !next)) return `${share.name} in a month with 9 judges`;
  return next ? `${next.company.name} earnings with 9 judges` : null;
}

/** What can change in the row. The rest stays as it is. */
interface Choice {
  kind?: SubjectKind;
  company?: number | null;
  horizon?: Horizon;
}

/**
 * Everything the Run screen knows and can do. It shows either a draft, which chat and
 * flow edit together, or a run. An edit after a run turns its lineup into the next draft.
 */
export function useRunScreen() {
  const [kept] = useState(beginDraft);
  const [place, setPlace] = useState<Place>(kept.place);
  /** Null until it is changed for the first time */
  const [draft, setDraft] = useState<Agent[] | null>(kept.team);
  /** The saved team that the draft is, as long as nobody changes its agents. After a reload it is
   * only the number of one, which is looked up. */
  const [chosenTeam, setChosenTeam] = useState<Team | number | null>(kept.number);
  const saved = useSavedTeam(chosenTeam, draft);
  const draftTeam = saved.team;
  /** Added by hand, for each thing to forecast */
  const [papers, setPapers] = useState<Papers>(kept.papers);
  /** The agents that Claude took the place of. The way back leads to them. */
  const [before, setBefore] = useState<Agent[] | null>(kept.before);
  const [log, setLog] = useState<Message[]>([hello(null)]);
  /** Why the team has changed although nobody touched it */
  const [teamNote, setTeamNote] = useState<string | null>(null);
  /** A start or cancel is on its way. Until it is through, nothing else can change. */
  const [busy, setBusy] = useState(false);
  /** The chat has not answered yet */
  const [asking, setAsking] = useState(false);
  /** Fields where the name of a model is half written */
  const [unfinished, setUnfinished] = useState(0);
  /** Why the last start or cancel did not work */
  const [problem, setProblem] = useState<string | null>(null);
  /** What a press did not do, although nothing is wrong */
  const [notice, setNotice] = useState<string | null>(null);
  /** What the user has said yes to: the words about a paid run that will not be scored */
  const [confirmed, setConfirmed] = useState<string | null>(null);
  /** Goes up with every change of event, draft or run, so that a late answer is noticed */
  const changes = useRef(0);
  const page = useRef<AbortController | null>(null);
  const following = useRun(place.run);
  const { take } = following;
  /** The address names a run of something else than it names itself. */
  const isStray =
    following.run !== null &&
    place.event !== null &&
    (following.run.event_id !== place.event || following.run.kind !== place.kind);
  const run = isStray ? null : following.run;
  const running = run?.status === "running";
  /** The address names a run that has not arrived yet */
  const loading = place.run !== null && !following.run && !following.missing;

  useEffect(() => {
    writeAddress(place);
  }, [place]);

  // A run on the screen is no draft.
  const unkept = useKeptDraft({ place, team: draft, number: saved.number, before, papers }, !run && !loading);

  useEffect(() => {
    const open = new AbortController();
    page.current = open;
    return () => {
      open.abort();
    };
  }, []);

  // Another tab may have started a run or changed the budget meanwhile, and a command may
  // have added companies.
  const visits = String(useVisits());
  const subject = useSubject(place, run, visits);
  const { kind, eventId, event, question, terms, company, isPast, trouble: ofSubject } = subject;
  const isPrice = kind === "price";
  const chosen = event !== null || question !== null || terms !== null;
  const indexName = event?.company.home_index ?? "index";

  const version = `${place.run ?? ""} ${run?.status ?? ""} ${visits}`;
  const budget = useAnswer(showBudget, `${version} ${run?.spent_usd ?? ""}`);
  const loadRuns = useCallback(() => listRuns(kind, eventId ?? 0), [kind, eventId]);

  // The next start sends these agents and documents, and nothing else. The price is for them.
  const defaults = useDefaultAgents();
  const claude = useClaude(defaults.agents);
  // A company whose next report is not known has nothing yet that a document could belong to.
  const choiceKey = isPrice ? `${company?.id ?? ""} ${place.horizon}` : "";
  const subjectKey = eventId === null ? choiceKey : `${kind} ${eventId}`;
  // The same choice has a number as soon as somebody else has asked it. The documents stay.
  const own: Added | undefined = papers[subjectKey] ?? (place.event === null ? papers[choiceKey] : undefined);
  const added = own?.documents ?? NO_DOCUMENTS;
  const alone = useAlone({
    wanted: place.alone,
    hasRun: run !== null || loading,
    kind,
    event: eventId,
    usual: claude.usual,
    draft,
    team: draftTeam,
    hasOwn: added.length > 0 && !own?.isRead,
  });
  /** Until then nothing says whether the agents are real, and nothing can be done with them. */
  const knowsTeam =
    run !== null || (draft !== null ? saved.known : defaults.known && claude.known && alone.known);
  const agents: Agent[] = run ? run.agents.map(plain) : (draft ?? alone.agents);
  const team: Team | null = !run
    ? draftTeam
    : run.made_from
      ? { id: run.lineup_id, madeFrom: run.made_from }
      : null;
  /** A run whose documents are read again. Nothing can be added to them. */
  const { reads } = alone;
  const documents = reads === null ? added : NO_DOCUMENTS;
  const sizes = useMemo(() => documents.map(sizeOf), [documents]);
  const priceOf = isPrice
    ? (eventId ?? (company && terms ? { company: company.id, horizon: place.horizon } : null))
    : null;
  const { check, checkAgain, checkNow, isStale, checkedAt } = useDraftCheck(
    run || !chosen || !knowsTeam || !alone.known ? null : draftOf(isPrice ? null : eventId, agents, team),
    priceOf,
    sizes,
    reads,
    budget.data?.limit_usd ?? null,
    `${visits} ${budget.data?.left_usd ?? ""}`,
  );
  /** What there is to forecast is still being asked for, so what is stored about it is as well. */
  const isPending =
    company !== null &&
    !chosen &&
    !subject.refusal &&
    !subject.trouble &&
    (isPrice || subject.ahead.data === null);

  // Other models would be another team, without the instruction of the owner.
  const isInstructed = team?.madeFrom != null;
  // One model alone gets its model from who has answered already.
  const offersClaude =
    !run && !loading && !place.alone && knowsTeam && !isInstructed && claude.connected && agents.some((one) => isFake(one.model));
  const withClaude = useDraftCheck(
    offersClaude && !isPending ? draftOf(isPrice ? null : eventId, claude.onClaude(agents), null) : null,
    isPrice && chosen ? priceOf : null,
    sizes,
    reads,
    budget.data?.limit_usd ?? null,
    `${visits} ${budget.data?.left_usd ?? ""}`,
  );

  // Asked with every new price as well, so that a run started elsewhere does not stay "on".
  const runs = useAnswer(eventId === null ? null : loadRuns, `${version} ${checkedAt ?? ""}`);
  const elsewhere = running
    ? undefined
    : runs.data?.find((other) => other.status === "running" && other.id !== place.run);

  const hurdles = hurdlesOf({
    agents,
    documents,
    budget: budget.data,
    check,
    typing: unfinished > 0,
    knowsTeam,
    confirmed,
  });
  if (knowsTeam && !alone.known) {
    hurdles.push({ kind: "checking", text: "Looking up what the agents have read" });
  }
  // Somebody who comes back right after the start must not start it once more by mistake.
  if (!run && eventId !== null && !runs.data && !runs.error) {
    hurdles.push({ kind: "checking", text: "Looking for a run that is on" });
  }

  const example = exampleOf(kind, company, subject.companies.data, subject.ahead.data);

  const tell = (...news: Message[]) => {
    setLog((before) => [...before, ...news]);
  };

  const report = setProblem;

  const trouble =
    ofSubject ??
    // While it runs, the page says so in its own words.
    (run ? null : following.error);
  const shares = subject.companies.data;
  const noShares = isPrice && !run && shares !== null && shares.length > 0 && !shares.some((one) => one.can_ask_share);
  const sources = useAnswer(noShares ? listSources : null, visits).data;
  const lists = [subject.companies.data, ...(isPrice ? [] : [subject.ahead.data])];
  const isEmpty = subject.companies.data?.length === 0;

  function retry() {
    subject.reload();
    budget.reload();
    following.lookAgain();
  }

  /** Back to a draft. What the chat said about the run stays readable. */
  function leaveRun(shown: Run | null) {
    if (!shown) return;
    const notes = narrate(shown, true, indexName).map((note): Message => ({ ...note, from: "app" }));
    // The last note about its agents says "are reading", and nothing here goes on with it.
    if (shown.status === "running") {
      const text = "That run goes on, also without this page.";
      notes.push({ id: `left-${shown.id}`, from: "app", text });
    }
    setLog((before) => [...before, ...notes.filter((n) => !before.some((m) => m.id === n.id))]);
  }

  /** Every change of event, draft or run goes through here. */
  function show(next: Place, agents: Agent[] | null = draft, team: Team | number | null = chosenTeam) {
    changes.current += 1;
    leaveRun(run);
    setProblem(null);
    setNotice(null);
    setConfirmed(null);
    setTeamNote(null);
    setDraft(agents);
    setChosenTeam(team);
    setPlace(next);
  }

  /** Where one model alone was, the team that waited meanwhile goes on. */
  function showTeam(next: Place) {
    const waiting = waitingTeam();
    show(next, waiting.team, waiting.number);
    setTeamNote(waiting.team ? WAITED : NOT_ALONE);
  }

  // The Back button of the browser
  const goBack = useEffectEvent(() => {
    const next = readAddress();
    const waiting = waitingTeam();
    if (place.alone && !next.alone) show(next, waiting.team, waiting.number);
    else if (next.alone && !(draft && isAlone(draft, draftTeam))) show(next, null, null);
    else show(next);
  });
  useEffect(() => {
    const back = () => {
      goBack();
    };
    window.addEventListener("popstate", back);
    return () => {
      window.removeEventListener("popstate", back);
    };
  }, []);

  /** A draft of one model alone. It is made for this one question. */
  const hasAlone = place.alone && !run;
  /** The same thing to forecast, as a draft. After a run it has a number. */
  const here: Place = run
    ? { kind, event: eventId, company: null, horizon: place.horizon, alone: false, run: null }
    : { ...place, alone: false, run: null };

  /** Why a draft that was one model alone does not go on as one, if it was to stand beside others */
  const teamAgain = (next: Agent[], saved: Team | null = null) =>
    isAlone(next, saved) || !(hasAlone || reads !== null) ? null : reads === null ? A_TEAM : `${A_TEAM} ${READS_ANEW}`;

  function edit(next: Agent[]) {
    if (busy || running || !knowsTeam) return;
    // Another model alone still stands beside the agents, and reads what they read.
    const kept = isSame(next, agents) ? team : null;
    show({ ...here, alone: hasAlone && isAlone(next, kept) }, next, kept);
    setTeamNote(team?.madeFrom && !kept ? noLonger(team) : teamAgain(next, kept));
  }

  /** One that was saved, or the usual one. It does not stand beside others as one model alone. */
  function chooseTeam(saved: Lineup | null) {
    if (busy || running || !knowsTeam) return;
    const next = saved?.agents.map(plain) ?? null;
    show(here, next, saved && { id: saved.id, madeFrom: saved.made_from });
  }

  /** A share and how far ahead, or a company whose next report it is about. Nothing is stored. */
  function choose({ kind: next = kind, company: id = company?.id ?? null, horizon = place.horizon }: Choice) {
    if (busy) return;
    const report = next === "earnings" ? subject.ahead.data?.find((e) => e.company.id === id) : undefined;
    const place = { ...here, kind: next, event: report?.id ?? null, company: report ? null : id, horizon };
    if (hasAlone) showTeam(place);
    else show(place);
  }

  function openRun(id: number) {
    if (!busy) show({ ...here, event: eventId, company: null, run: id });
  }

  const wentWrong = (error: unknown) => `That did not work. ${sentence(messageOf(error))}`;

  async function send(text: string) {
    if (busy || asking || running || loading || !knowsTeam) return;
    const before = changes.current;
    setAsking(true);
    leaveRun(run);
    tell(message("me", text));
    try {
      // A question that the address names has a span of its own.
      const span = question?.horizon ?? place.horizon;
      const about: ChatAbout = { kind, company_id: company?.id ?? null, horizon: span };
      const answer = await sendChat(text, draftOf(isPrice ? null : eventId, agents, team), sizes, about, isPrice ? null : reads);
      if (changes.current !== before) {
        tell(message("app", TOO_LATE));
      } else {
        // The rest of the reply is what the page itself keeps on show. Without a company it
        // shows none of that.
        const { about: now } = answer;
        const news = answer.event || now.kind === "price" ? answer.changed : answer.reply;
        if (news) tell(message("app", news));
        const found = answer.draft.event_id ?? null;
        const there: Place =
          found !== null
            ? { ...here, kind: "earnings", event: found, company: null }
            : !answer.chosen
              ? here
              : { ...here, kind: now.kind, event: null, company: now.company_id ?? null, horizon: now.horizon };
        const next = answer.draft.lineup.agents;
        const number = answer.draft.lineup_id ?? null;
        // Whoever only names another question gets the usual team for it, as with the lists. A team
        // that was asked for by its number stays, even if its agents look like the ones before.
        const same = number === null && JSON.stringify(next) === JSON.stringify(agents);
        const asked = number === null ? null : { id: number, madeFrom: answer.made_from };
        const stays = hasAlone && !answer.chosen && isAlone(next, asked);
        if (hasAlone && same && answer.chosen) showTeam(there);
        else {
          show({ ...there, alone: stays }, next, asked);
          setTeamNote(answer.chosen ? null : teamAgain(next, asked));
        }
      }
    } catch (error) {
      tell(
        error instanceof ApiError && error.unknownAddress
          ? message("app", "This server has no chat yet. Click a step to change the team.")
          : message("problem", wentWrong(error)),
      );
    }
    setAsking(false);
  }

  /**
   * What the page knew was out of date. If the draft has a hurdle now, it stands beside the
   * button, so the chat does not repeat it.
   */
  async function refused(error: ApiError) {
    subject.reloadFacts();
    budget.reload();
    const now = await checkNow();
    const seen =
      (now.state === "checked" && !now.can_start) ||
      (repeatOf(now) !== null && repeatOf(now) !== confirmed) ||
      (documents.length === 0 && readingOf(now)?.problem != null);
    report(seen ? "The run did not start." : wentWrong(error));
  }

  /** The run may be on although the start got no answer, so look before it can be repeated. */
  async function recover(event: number, newest: number | null) {
    const gone = page.current?.signal;
    if (!gone) return;
    report("The answer got lost. Checking for about a minute whether the run has started all the same.");
    const found = await findLostRun(kind, event, newest, gone);
    if (gone.aborted) return;
    runs.reload();
    if (found === "none") {
      report(
        "The answer got lost, and no new run has shown up for a minute. It could still come, so if you start again, there may be two.",
      );
    } else if (found === "unknown") {
      report("The answer got lost. The run may have started all the same.");
    } else {
      // With the run at hand, the page goes from the draft to the run without a gap.
      const run = await showRun(found.id, gone).catch(() => null);
      if (run) take(run);
      setProblem(null);
      hasStarted(event);
      const when = showWhen(found.started_at);
      tell(message("app", `The answer got lost, but this run is there. It started ${when}.`));
      setPlace({ ...here, event, company: null, run: found.id });
    }
  }

  /**
   * Stores the question that stands on the page, and nothing else: if its terms have changed
   * meanwhile, it says so. Null if there is no question to start with.
   */
  async function askFirst(): Promise<number | null> {
    if (!company || !terms) return null;
    try {
      const question = await askPrice(company.id, { horizon: place.horizon }, terms);
      subject.setStored(question);
      return question.id;
    } catch (error) {
      const code = refusedOf(error)?.code;
      if (error instanceof ApiError && error.lost) report(LOST_QUESTION);
      else if (code === "terms_changed") report(NEW_TERMS);
      else if (code === "asked_already") report(ASKED_ELSEWHERE);
      else report(problemOf(error, company.name).text);
      subject.lookAgain(code === "terms_changed" ? terms : null);
      return null;
    }
  }

  /**
   * The question has a number now. Whoever comes back to the choice must not find the terms of one
   * that nobody has asked, and the documents added by hand go along.
   */
  function keep(id: number) {
    if (eventId !== null) return;
    subject.lookAgain(terms);
    setPapers((all) => ({ ...without(all, [choiceKey]), ...ofNumber(id, false) }));
  }

  /** The documents added by hand, for a question that has a number now */
  const ofNumber = (id: number, isRead: boolean): Papers =>
    company && documents.length > 0 ? { [`${kind} ${id}`]: { company: company.id, documents, isRead } } : {};

  /**
   * The draft is a run now. Its documents stay on the page for the next one, but a new load of the
   * page begins without them. Those of other questions are not touched.
   */
  function hasStarted(id: number) {
    const keys = [`${kind} ${id}`, ...(place.event === null ? [choiceKey] : [])];
    // Read again are those of the agents. What was added by hand waits as before.
    if (reads === null) setPapers((all) => ({ ...without(all, keys), ...ofNumber(id, true) }));
    forgetStarted(place, reads === null ? without(papers, keys) : papers);
  }

  async function start() {
    if (busy || !chosen || run || hurdles.length > 0) return;
    if (isStale()) {
      checkAgain();
      return;
    }
    const lineup = team ? agents : inOrder(agents);
    const unscored = repeatOf(check) !== null; // Without a yes, it would be a hurdle.
    // A question that is only being stored now cannot have a run yet.
    const newest =
      eventId === null ? 0 : runs.data ? Math.max(0, ...runs.data.map((r) => r.id)) : null;
    changes.current += 1;
    setBusy(true);
    setProblem(null);
    // The team first, because a question can never be taken back.
    let number: number;
    try {
      // The same agents without their number would be the team without its instruction.
      number = team?.id ?? (await saveLineup(describe(lineup), lineup)).id;
    } catch (error) {
      report(error instanceof ApiError && error.lost ? LOST_TEAM : wentWrong(error));
      setBusy(false);
      return;
    }
    const id = eventId ?? (await askFirst());
    if (id === null) {
      setBusy(false);
      return;
    }
    const there: Place = { ...here, event: id, company: null };
    try {
      const started = await startRun(kind, id, number, reads === null ? documents : { ofRun: reads }, unscored);
      setDraft(lineup);
      setConfirmed(null);
      // The next run gets a price of its own, and this one may have got a newer estimate.
      checkAgain();
      subject.reloadFacts();
      take(started);
      if (eventId === null) subject.lookAgain(terms);
      hasStarted(id);
      setPlace({ ...there, run: started.id });
    } catch (error) {
      // The question is stored now, so the page holds on to it.
      if (eventId === null) {
        keep(id);
        setPlace(there);
      }
      if (error instanceof ApiError && error.lost) await recover(id, newest);
      else if (eventId !== null && error instanceof ApiError && error.status === 409) await refused(error);
      else if (eventId === null)
        report(`The question is stored, but the run did not start. ${sentence(messageOf(error))}`);
      else report(wentWrong(error));
    }
    setBusy(false);
  }

  async function cancel() {
    if (busy || !run) return;
    setBusy(true);
    setProblem(null);
    try {
      take(await cancelRun(run.id));
    } catch (error) {
      // It can end while the press is on its way. That is no mistake, and the page shows how.
      const ended = error instanceof ApiError && error.status === 409 ? await showRun(run.id).catch(() => null) : null;
      if (ended && ended.status !== "running") {
        take(ended);
        setNotice(ALREADY_OVER);
      } else report(wentWrong(error));
    }
    setBusy(false);
  }

  /** Counts, because several fields can be open. */
  const setTyping = useCallback((open: boolean) => {
    setUnfinished((fields) => fields + (open ? 1 : -1));
  }, []);

  const setDocuments = (next: NewDocument[]) => {
    if (!chosen || !company || busy || run) return;
    const now = { company: company.id, documents: next, isRead: false };
    setPapers((all) => ({ ...(place.event === null ? without(all, [choiceKey]) : all), [subjectKey]: now }));
  };
  /** Added by hand for another question about the same company */
  const elsewhereAdded = allOf(
    Object.fromEntries(
      Object.entries(papers).filter(([key, one]) => key !== subjectKey && one.company === company?.id),
    ),
  ).filter((document) => !added.includes(document));

  /** Nothing of the draft is left, here or in the storage of the browser. */
  function startOver() {
    if (busy || running) return;
    forgetDraft();
    setPapers({});
    setBefore(null);
    show(EMPTY, null, null);
  }

  /** Who works again after the way back. A team that began with Claude has nobody before it but
   * those of the settings. */
  const goBackTo = () => onModelsOf(agents, before ?? defaults.agents);

  /** Only another draft. What it costs stands there before anything can start. */
  function chooseModels(real: boolean) {
    if (busy || running || !knowsTeam) return;
    claude.remember(real);
    if (real) setBefore(agents);
    edit(real ? claude.onClaude(agents) : goBackTo());
  }

  return {
    ...following,
    run,
    loading,
    /** The run that the address names, if there is none, or none about what it names as well */
    noRun: following.missing || isStray ? place.run : null,
    running,
    kind,
    companies: subject.companies.data,
    company,
    horizon: place.horizon,
    /** A question or a report with a number was named, not a company and how far ahead */
    named: run !== null || place.event !== null,
    event,
    /** The one on the screen, or null if it is about a report or not stored yet */
    question,
    /** What a new question would say. It is only stored with the press on start. */
    terms,
    /** Why there is no question about this share */
    refusal: subject.refusal,
    /** No price is known of any share, and none can come in. */
    cannotAskShares: noShares && !question && sources !== null && !hasPrices(sources),
    /** Something new was collected */
    lookAgain: subject.reload,
    /** Why the question that the address names is not there */
    questionError: subject.questionError,
    /** Whether the reports ahead are known */
    knowsReports: subject.ahead.data !== null,
    noReport: subject.noReport,
    index: indexName,
    /** Why the page cannot load what it is about, or could not load it again */
    trouble,
    /** Something to choose from, or to look at, is there. Without it no step can be used. */
    blocked: !run && !chosen && (isEmpty || (trouble !== null && lists.includes(null))),
    retry,
    /** What is to be forecast has arrived, whatever its kind */
    chosen,
    /** The API refuses to forecast a report that is out, or a question after its deadline. */
    ahead: chosen && !isPast && (isPrice || subject.ahead.data !== null),
    past: (event !== null || question !== null) && isPast,
    /** What was asked about has happened, so nothing is probable any more. */
    over: subject.isOver,
    eventId,
    runs: runs.data ?? [],
    agents,
    knowsTeam,
    team,
    /** Nobody has changed the team that a new draft begins with */
    isUsual: !team && isSame(agents, claude.usual),
    chooseTeam,
    /** Why a draft of one model alone has this one */
    aloneNote: alone.note,
    /** What helps if the page could not look up who has answered alone */
    retryAlone: alone.retry,
    aloneSpent: alone.spent,
    notice,
    teamNote: run ? null : (saved.note ?? teamNote),
    /** Those of the draft, or those that the run on the screen has read */
    documents: run ? run.documents : reads === null ? documents : alone.documents,
    /** Those of the draft that this browser cannot keep over a reload */
    unkept: documents.filter((document) => unkept.documents.includes(document)),
    isTeamUnkept: !run && unkept.team,
    /** Added for another question about this company, where they still are */
    addedElsewhere: run || reads !== null ? NO_DOCUMENTS : elsewhereAdded,
    useThemHere: () => {
      setDocuments([...added, ...elsewhereAdded].slice(0, MOST_DOCUMENTS));
    },
    /** What the next run would read is being asked for, and an answer will come. */
    looking: check.state === "checking" && (chosen || isPending),
    /** Something of a draft is there that can be thrown away. */
    canStartOver: !run && !loading && (draft !== null || allOf(papers).length > 0 || place.event !== null || place.company !== null),
    /** How many documents would go with it, whatever they are about */
    addedInAll: allOf(papers).length,
    startOver,
    /** The step to real agents, and back. Null if there is nothing to step from or to. */
    claude: offersClaude
      ? { is: "offered" as const, check: withClaude.check, agents: claude.onClaude(agents) }
      : claude.connected && claude.wanted && !run && !loading && !place.alone && knowsTeam && !isInstructed
        ? { is: "used" as const, isBackToTest: goBackTo().every((one) => isFake(one.model)) }
        : null,
    chooseModels,
    /** The draft reads what the agents have read, and nothing else. */
    readsTheSame: reads !== null,
    leftOut: run?.left_out ?? [],
    /** A run of this event that is on, but not on the screen */
    elsewhere: elsewhere?.id ?? null,
    log: log.map((one) => (one.id === HELLO ? hello(example) : one)),
    /** Something that can really be typed now, or null if no company has a report ahead */
    example,
    busy,
    asking,
    problem,
    hurdles,
    check,
    checkAgain,
    confirmRepeat: () => {
      setConfirmed(repeatOf(check));
    },
    budget,
    edit,
    setTyping,
    setJudges: (count: number) => {
      edit(setCount(agents, "judge", count));
    },
    choose,
    openRun,
    send,
    start,
    cancel,
    addDocument: (document: NewDocument) => {
      setDocuments([...documents, document]);
    },
    removeDocument: (place: number) => {
      setDocuments(documents.filter((_, i) => i !== place));
    },
  };
}

export type RunScreen = ReturnType<typeof useRunScreen>;
