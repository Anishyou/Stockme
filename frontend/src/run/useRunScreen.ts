import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { showBudget } from "../api/budget";
import { sendChat } from "../api/chat";
import { askPrice, refusedOf } from "../api/prices";
import { ApiError, messageOf } from "../api/request";
import { cancelRun, listRuns, showRun, startRun } from "../api/runs";
import type { Agent, Horizon, LeftOutDocument, NewDocument, Run, SubjectKind } from "../api/types";
import { useVisits } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { readAddress, writeAddress, type Place } from "./address";
import type { Message } from "./Chat";
import { hurdlesOf, readingOf, repeatOf } from "./hurdle";
import { problemOf } from "../prices/words";
import { describe, inOrder, setCount } from "./lineup";
import { findLostRun } from "./lostRun";
import { narrate } from "./progress";
import { useAlone } from "./useAlone";
import { useDefaultAgents, useDraftCheck } from "./useDraftCheck";
import { useRun } from "./useRun";
import { useSubject } from "./useSubject";

const HELLO = "hello";
/** What can be typed. It never promises what the chat cannot do, which is a share. */
const hello = (kind: SubjectKind, example: string | null): Message => ({
  id: HELLO,
  from: "app",
  text:
    kind === "earnings" && example
      ? `You can also type it, such as "${example}". Nothing starts until you press start.`
      : 'You can also change the team by typing, such as "use 9 judges". What to forecast is chosen beside the start button. Nothing starts until you press start.',
});

const TOO_LATE =
  "The team or the question has changed since you asked, so this answer was not used. Ask again if you still want it.";

/** It would take the page to a report, which is another question than the one on it. */
const ONLY_REPORTS =
  "By typing I can only find earnings reports, so this stays the question about the share. To change it, use the lists beside the start button. The team is as you asked.";
/** The same where no share was chosen yet, so that the report can take its place */
const FROM_SHARES = "By typing I can only set up earnings reports, so this is about one now.";

let messages = 0;
const message = (from: Message["from"], text: string): Message => ({
  id: `message-${++messages}`,
  from,
  text,
});

const LOST_QUESTION =
  "The answer got lost, so nothing has started. Press start again: no question is stored twice.";
const NEW_TERMS =
  "The question has changed since you looked: a new closing price came in, or time has passed. Nothing was stored or started. Look at it once more, then press start.";
const ASKED_ELSEWHERE =
  "This question has just been asked somewhere else, so nothing has started. Look at it once more, then press start.";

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
  const [place, setPlace] = useState<Place>(readAddress);
  /** Null until it is changed for the first time */
  const [draft, setDraft] = useState<Agent[] | null>(null);
  const [papers, setPapers] = useState<Record<number, NewDocument[]>>({});
  /** The service names them only once, in its answer to the start */
  const [leftOut, setLeftOut] = useState<Record<number, LeftOutDocument[]>>({});
  const [log, setLog] = useState<Message[]>([hello("price", null)]);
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
  const alone = useAlone(place, defaults.agents);
  /** Until then nothing says whether the agents are real, and nothing can be done with them. */
  const knowsTeam = run !== null || draft !== null || (defaults.known && alone.known);
  const agents: Agent[] = run ? run.agents.map(plain) : (draft ?? alone.agents);
  const documents = (eventId !== null && papers[eventId]) || NO_DOCUMENTS;
  const sizes = useMemo(() => documents.map(sizeOf), [documents]);
  const { check, checkAgain, checkNow, isStale, checkedAt } = useDraftCheck(
    run || !chosen || !knowsTeam ? null : draftOf(isPrice ? null : eventId, agents),
    isPrice ? (eventId ?? (company && terms ? { company: company.id, horizon: place.horizon } : null)) : null,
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
    knowsTeam,
    price: isPrice,
    confirmed,
  });

  // Asked with every new price as well, so that a run started elsewhere does not stay "on".
  const runs = useAnswer(eventId === null ? null : loadRuns, `${version} ${checkedAt ?? ""}`);
  const elsewhere = running
    ? undefined
    : runs.data?.find((other) => other.status === "running" && other.id !== place.run);

  const first = event ?? subject.ahead.data?.[0];
  const example = first ? `research ${first.company.name} with 5 judges` : null;

  const tell = (...news: Message[]) => {
    setLog((before) => [...before, ...news]);
  };

  const report = setProblem;

  const trouble =
    ofSubject ??
    // While it runs, the page says so in its own words.
    (run ? null : following.error);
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

  /** The same thing to forecast, as a draft. After a run it has a number. */
  const here: Place = run
    ? { kind, event: eventId, company: null, horizon: place.horizon, alone: false, run: null }
    : { ...place, alone: false, run: null };

  function edit(next: Agent[]) {
    if (!busy && !running && knowsTeam) show(here, next);
  }

  /** A share and how far ahead, or a company whose next report it is about. Nothing is stored. */
  function choose({ kind: next = kind, company: id = company?.id ?? null, horizon = place.horizon }: Choice) {
    if (busy) return;
    const report = next === "earnings" ? subject.ahead.data?.find((e) => e.company.id === id) : undefined;
    const place = { ...here, kind: next, event: report?.id ?? null, company: report ? null : id, horizon };
    show(place, draft ?? (here.alone ? agents : draft));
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
      const answer = await sendChat(text, draftOf(isPrice ? null : eventId, agents), sizes);
      if (changes.current !== before) {
        tell(message("app", TOO_LATE));
      } else if (isPrice) {
        const found = answer.draft.event_id ?? null;
        const isOpen = found !== null && !company;
        const news = found === null ? answer.changed : isOpen ? `${FROM_SHARES} ${answer.changed}` : ONLY_REPORTS;
        if (news) tell(message("app", news));
        show(
          isOpen ? { ...here, kind: "earnings", event: found, company: null } : here,
          answer.draft.lineup.agents,
        );
      } else {
        // The rest of the reply is what the page itself keeps on show. Without a company it
        // shows none of that.
        const news = answer.event ? answer.changed : answer.reply;
        if (news) tell(message("app", news));
        const found = answer.draft.event_id ?? null;
        show(
          found === null ? here : { ...here, event: found, company: null },
          answer.draft.lineup.agents,
        );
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

  async function start() {
    if (busy || !chosen || run || hurdles.length > 0) return;
    if (isStale()) {
      checkAgain();
      return;
    }
    const lineup = inOrder(agents);
    const unscored = repeatOf(check) !== null; // Without a yes, it would be a hurdle.
    // A question that is only being stored now cannot have a run yet.
    const newest =
      eventId === null ? 0 : runs.data ? Math.max(0, ...runs.data.map((r) => r.id)) : null;
    changes.current += 1;
    setBusy(true);
    setProblem(null);
    const id = eventId ?? (await askFirst());
    if (id === null) {
      setBusy(false);
      return;
    }
    const there: Place = { ...here, event: id, company: null };
    try {
      const started = await startRun(kind, id, describe(lineup), lineup, documents, unscored);
      setDraft(lineup);
      setConfirmed(null);
      setLeftOut((all) => ({ ...all, [started.run.id]: started.leftOut }));
      // The next run gets a price of its own, and this one may have got a newer estimate.
      checkAgain();
      subject.reloadFacts();
      take(started.run);
      setPlace({ ...there, run: started.run.id });
    } catch (error) {
      // The question is stored now, so the page holds on to it.
      if (eventId === null) setPlace(there);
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
    /** Why a draft of one model alone has this one */
    aloneNote: run || draft ? null : alone.note,
    aloneSpent: !run && !draft && alone.spent,
    /** Those of the draft, or those that the run on the screen has read */
    documents: run ? run.documents : documents,
    leftOut: (run && leftOut[run.id]) ?? [],
    /** A run of this event that is on, but not on the screen */
    elsewhere: elsewhere?.id ?? null,
    log: log.map((one) => (one.id === HELLO ? hello(kind, example) : one)),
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
