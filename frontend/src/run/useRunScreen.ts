import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { showBudget } from "../api/budget";
import { sendChat } from "../api/chat";
import { listOpenQuestions, showPriceQuestion } from "../api/prices";
import { ApiError, messageOf } from "../api/request";
import { cancelRun, listCompanies, listEvents, listRuns, showRun, startRun } from "../api/runs";
import type { Agent, LeftOutDocument, NewDocument, Run, SubjectKind } from "../api/types";
import { useVisits } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { useAnswer } from "../lib/useAnswer";
import { useHasPassed } from "../lib/useHasPassed";
import { sentence } from "../lib/words";
import { readAddress, writeAddress, type Place } from "./address";
import type { Message } from "./Chat";
import { hurdlesOf, readingOf, repeatOf } from "./hurdle";
import { describe, inOrder, setCount } from "./lineup";
import { findLostRun } from "./lostRun";
import { narrate } from "./progress";
import { useDefaultAgents, useDraftCheck } from "./useDraftCheck";
import { useRun } from "./useRun";

const HELLO = "hello";
const hello = (chosen: boolean): Message => ({
  id: HELLO,
  from: "app",
  text: chosen
    ? 'Tell me what to change, such as "use 9 judges". Nothing starts until you press start.'
    : "Pick a company, or tell me what to research. Nothing starts until you press start.",
});

const TOO_LATE =
  "The lineup has changed since you asked, so this answer was not used. Ask again if you still want it.";

/** It would take the page to a report, which is another question than the one on it. */
const ONLY_REPORTS =
  "I can only look up earnings reports, so this stays the question about the share price. To change the question, use the list at the top. The lineup is as you asked.";

let messages = 0;
const message = (from: Message["from"], text: string): Message => ({
  id: `message-${++messages}`,
  from,
  text,
});

const upcomingEvents = () => listEvents(true);
const allEvents = () => listEvents(false);
const NO_DOCUMENTS: NewDocument[] = [];

const text = new TextEncoder();
const sizeOf = (document: NewDocument) => ({
  text_bytes: text.encode(document.text).length,
  title_bytes: text.encode(document.title).length,
});

const plain = ({ role, model }: Agent): Agent => ({ role, model });

const draftOf = (event: number | null, agents: Agent[]) => ({
  event_id: event,
  lineup: { name: describe(agents), agents },
});

/**
 * Everything the Run screen knows and can do. It shows either a draft, which chat and
 * flow edit together, or a run. An edit after a run turns its lineup into the next draft.
 */
export function useRunScreen() {
  const [place, setPlace] = useState<Place>(readAddress);
  /** Null until it is changed for the first time */
  const [draft, setDraft] = useState<Agent[] | null>(null);
  const [papers, setPapers] = useState<Record<number, NewDocument[]>>({});
  /** The service names them only once, in its answer to the start */
  const [leftOut, setLeftOut] = useState<Record<number, LeftOutDocument[]>>({});
  const [log, setLog] = useState<Message[]>([hello(false)]);
  /** A start or cancel is on its way. Until it is through, nothing else can change. */
  const [busy, setBusy] = useState(false);
  /** The chat has not answered yet */
  const [asking, setAsking] = useState(false);
  /** Fields where the name of a model is half written */
  const [unfinished, setUnfinished] = useState(0);
  /** Why the last start or cancel did not work */
  const [problem, setProblem] = useState<string | null>(null);
  /** What the user has said yes to: the words about a paid run that will not be scored */
  const [confirmed, setConfirmed] = useState<string | null>(null);
  /** Goes up with every change of event, draft or run, so that a late answer is noticed */
  const changes = useRef(0);
  const page = useRef<AbortController | null>(null);
  const following = useRun(place.run);
  const { run, take } = following;
  const running = run?.status === "running";
  /** The address names a run that has not arrived yet */
  const loading = place.run !== null && !run && !following.missing;

  useEffect(() => {
    writeAddress(place);
  }, [place]);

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
  const ahead = useAnswer(upcomingEvents, visits);
  const eventId = run?.event_id ?? place.event;
  // An address can name only the run. Then the run says what it is about.
  const kind: SubjectKind = run?.kind ?? place.kind;
  const isPrice = kind === "price";
  // A run of the past can be opened by its address, but its event is not ahead any more.
  const isOut = !isPrice && ahead.data !== null && !ahead.data.some((e) => e.id === eventId);
  const past = useAnswer(eventId !== null && isOut ? allEvents : null);
  const event = isPrice
    ? null
    : ([...(ahead.data ?? []), ...(past.data ?? [])].find((e) => e.id === eventId) ?? null);

  const indexName = event?.company.home_index ?? "index";
  /** The address names a report that does not exist. */
  const noReport =
    // The list holds no more than 500, so with that many it cannot be told.
    !isPrice && eventId !== null && !event && ahead.data !== null && (past.data?.length ?? 500) < 500;

  // Questions about the share price. Without their list, the reports are still there.
  const questions = useAnswer(listOpenQuestions, visits);
  const loadQuestion = useCallback(() => showPriceQuestion(eventId ?? 0), [eventId]);
  const asked = useAnswer(isPrice && eventId !== null ? loadQuestion : null, visits);
  const question = asked.data;
  const isLate = useHasPassed(question?.lock_before, visits, question);
  const isPast = isPrice ? isLate : isOut;

  // What there is to begin with. The address can also name an event that is gone.
  const nothing = !isPrice && !event && ahead.data?.length === 0 && (eventId === null || past.data !== null);
  const companies = useAnswer(nothing ? listCompanies : null, visits);

  const version = `${place.run ?? ""} ${run?.status ?? ""} ${visits}`;
  const budget = useAnswer(showBudget, `${version} ${run?.spent_usd ?? ""}`);
  const loadRuns = useCallback(() => listRuns(kind, eventId ?? 0), [kind, eventId]);

  // The next start sends these agents and documents, and nothing else. The price is for them.
  const defaults = useDefaultAgents();
  const agents: Agent[] = run ? run.agents.map(plain) : (draft ?? defaults);
  const documents = (eventId !== null && papers[eventId]) || NO_DOCUMENTS;
  const sizes = useMemo(() => documents.map(sizeOf), [documents]);
  const { check, checkAgain, checkNow, isStale, checkedAt } = useDraftCheck(
    run ? null : draftOf(isPrice ? null : eventId, agents),
    isPrice ? eventId : null,
    sizes,
    budget.data?.limit_usd ?? null,
    `${visits} ${budget.data?.left_usd ?? ""}`,
  );
  const hurdles = hurdlesOf({
    agents,
    documents,
    budget: budget.data,
    check,
    typing: unfinished > 0,
    price: isPrice,
    confirmed,
  });

  // Asked with every new price as well, so that a run started elsewhere does not stay "on".
  const runs = useAnswer(eventId === null ? null : loadRuns, `${version} ${checkedAt ?? ""}`);
  const elsewhere = running
    ? undefined
    : runs.data?.find((other) => other.status === "running" && other.id !== place.run);

  const tell = (...news: Message[]) => {
    setLog((before) => [...before, ...news]);
  };

  function report(text: string) {
    setProblem(text);
    tell(message("problem", text));
  }

  // Without one of these there is nothing to forecast, and nobody could choose anything else.
  const trouble =
    (isPrice ? (asked.error?.status === 404 ? null : asked.error) : ahead.error ?? past.error) ??
    // While it runs, the page says so in its own words.
    (run ? null : following.error);
  const usable = run !== null || event !== null || question !== null;
  /** No report is ahead, and there is no question about a share price either. */
  const isEmpty = !usable && !isPrice && ahead.data?.length === 0 && questions.data?.length === 0;

  function retry() {
    ahead.reload();
    past.reload();
    questions.reload();
    asked.reload();
    budget.reload();
    following.lookAgain();
  }

  /** Back to a draft. What the chat said about the run stays readable. */
  function leaveRun(shown: Run | null) {
    if (!shown) return;
    const notes = narrate(shown, true, indexName).map((note): Message => ({ ...note, from: "app" }));
    setLog((before) => [...before, ...notes.filter((n) => !before.some((m) => m.id === n.id))]);
  }

  /** Every change of event, draft or run goes through here. */
  function show(next: Place, agents: Agent[] | null = draft) {
    changes.current += 1;
    leaveRun(run);
    setProblem(null);
    setConfirmed(null);
    setDraft(agents);
    setPlace(next);
  }

  // The Back button of the browser
  const goBack = useEffectEvent(() => {
    show(readAddress());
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

  function edit(next: Agent[]) {
    if (!busy && !running) show({ kind, event: eventId, run: null }, next);
  }

  function chooseEvent(kind: SubjectKind, id: number) {
    if (!busy) show({ kind, event: id, run: null }, agents);
  }

  function openRun(id: number) {
    if (!busy) show({ kind, event: eventId, run: id });
  }

  const wentWrong = (error: unknown) => `That did not work. ${sentence(messageOf(error))}`;

  async function send(text: string) {
    if (busy || asking || running || loading) return;
    const before = changes.current;
    setAsking(true);
    leaveRun(run);
    tell(message("me", text));
    try {
      const answer = await sendChat(text, draftOf(isPrice ? null : eventId, agents), sizes);
      if (changes.current !== before) {
        tell(message("app", TOO_LATE));
      } else if (isPrice) {
        const news = answer.draft.event_id == null ? answer.changed : ONLY_REPORTS;
        if (news) tell(message("app", news));
        show({ kind, event: eventId, run: null }, answer.draft.lineup.agents);
      } else {
        // The rest of the reply is what the page itself keeps on show. Without a company it
        // shows none of that.
        const news = answer.event ? answer.changed : answer.reply;
        if (news) tell(message("app", news));
        show({ kind, event: answer.draft.event_id ?? null, run: null }, answer.draft.lineup.agents);
      }
    } catch (error) {
      tell(
        error instanceof ApiError && error.unknownAddress
          ? message("app", "This server has no chat yet. Click a step to change the lineup.")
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
    if (isPrice) asked.reload();
    else ahead.reload();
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
      const when = showWhen(found.started_at);
      tell(message("app", `The answer got lost, but this run is there. It started ${when}.`));
      setPlace({ kind, event, run: found.id });
    }
  }

  async function start() {
    if (busy || eventId === null || run || hurdles.length > 0) return;
    if (isStale()) {
      checkAgain();
      return;
    }
    const lineup = inOrder(agents);
    const unscored = repeatOf(check) !== null; // Without a yes, it would be a hurdle.
    const newest = runs.data ? Math.max(0, ...runs.data.map((r) => r.id)) : null;
    changes.current += 1;
    setBusy(true);
    setProblem(null);
    try {
      const started = await startRun(kind, eventId, describe(lineup), lineup, documents, unscored);
      setDraft(lineup);
      setConfirmed(null);
      setLeftOut((all) => ({ ...all, [started.run.id]: started.leftOut }));
      // The next run gets a price of its own, and this one may have got a newer estimate.
      checkAgain();
      ahead.reload();
      take(started.run);
      setPlace({ kind, event: eventId, run: started.run.id });
    } catch (error) {
      if (error instanceof ApiError && error.lost) await recover(eventId, newest);
      else if (error instanceof ApiError && error.status === 409) await refused(error);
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
      report(wentWrong(error));
    }
    setBusy(false);
  }

  /** Counts, because several fields can be open. */
  const setTyping = useCallback((open: boolean) => {
    setUnfinished((fields) => fields + (open ? 1 : -1));
  }, []);

  const setDocuments = (next: NewDocument[]) => {
    if (eventId !== null && !busy && !run) setPapers((all) => ({ ...all, [eventId]: next }));
  };

  return {
    ...following,
    loading,
    runId: place.run,
    running,
    kind,
    events: ahead,
    event,
    /** Price questions that can still be forecast */
    questions: questions.data ?? [],
    /** The one on the screen, or null if it is about a report */
    question,
    /** Why it is not there */
    questionError: asked.error,
    noReport,
    index: indexName,
    /** Why the page cannot load what it is about, or could not load it again */
    trouble,
    /** Something to choose from, or to look at, is there. Without it no step can be used. */
    blocked: !usable && ((trouble !== null && (isPrice || ahead.data === null)) || isEmpty),
    retry,
    /** What is to be forecast has arrived, whatever its kind */
    chosen: event !== null || question !== null,
    /** The API refuses to forecast a report that is out, or a question after its deadline. */
    ahead: (isPrice ? question !== null : ahead.data !== null) && !isPast,
    past: (event !== null || question !== null) && isPast,
    /** Null unless no report is ahead */
    companies: companies.data,
    eventId,
    runs: runs.data ?? [],
    agents,
    /** Those of the draft, or those that the run on the screen has read */
    documents: run ? run.documents : documents,
    leftOut: (run && leftOut[run.id]) ?? [],
    /** A run of this event that is on, but not on the screen */
    elsewhere: elsewhere?.id ?? null,
    log: log.map((one) => (one.id === HELLO ? hello(eventId !== null && !noReport) : one)),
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
    chooseEvent,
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
