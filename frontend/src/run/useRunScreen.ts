import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { showBudget } from "../api/budget";
import { sendChat } from "../api/chat";
import { ApiError, messageOf } from "../api/request";
import { cancelRun, listCompanies, listEvents, listRuns, showRun, startRun } from "../api/runs";
import type { Agent, LeftOutDocument, NewDocument, Run } from "../api/types";
import { useVisits } from "../lib/browser";
import { showWhen } from "../lib/dates";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { readAddress, writeAddress, type Place } from "./address";
import type { Message } from "./Chat";
import { budgetHurdle, figuresOf, hurdlesOf } from "./hurdle";
import { describe, inOrder, setCount } from "./lineup";
import { findLostRun } from "./lostRun";
import { narrate } from "./progress";
import { SET_BUDGET, replyOf, storedOf } from "./serviceWords";
import { useDefaultAgents, useDraftCheck } from "./useDraftCheck";
import { useRun } from "./useRun";

const HELLO: Message = {
  id: "hello",
  from: "app",
  text: "Pick a company, or tell me what to research. Nothing starts until you press start.",
};

const TOO_LATE =
  "The lineup has changed since you asked, so this answer was not used. Ask again if you still want it.";

let messages = 0;
const message = (from: Message["from"], text: string): Message => ({
  id: `message-${++messages}`,
  from,
  text,
});

const upcomingEvents = () => listEvents(true);
const allEvents = () => listEvents(false);
const NO_DOCUMENTS: NewDocument[] = [];

/** What only the page that started a run knows about it */
interface Sent {
  documents: NewDocument[];
  leftOut: LeftOutDocument[];
}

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
  const [sent, setSent] = useState<Record<number, Sent>>({});
  const [log, setLog] = useState<Message[]>([HELLO]);
  /** A start or cancel is on its way. Until it is through, nothing else can change. */
  const [busy, setBusy] = useState(false);
  /** The chat has not answered yet */
  const [asking, setAsking] = useState(false);
  /** Why the last start or cancel did not work */
  const [problem, setProblem] = useState<string | null>(null);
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
  // A run of the past can be opened by its address, but its event is not ahead any more.
  const isPast = ahead.data !== null && !ahead.data.some((e) => e.id === eventId);
  const past = useAnswer(eventId !== null && isPast ? allEvents : null);
  const event = [...(ahead.data ?? []), ...(past.data ?? [])].find((e) => e.id === eventId) ?? null;

  // What there is to begin with. The address can also name an event that is gone.
  const nothing = !event && ahead.data?.length === 0 && (eventId === null || past.data !== null);
  const companies = useAnswer(nothing ? listCompanies : null, visits);

  const version = `${place.run ?? ""} ${run?.status ?? ""} ${visits}`;
  const budget = useAnswer(showBudget, `${version} ${run?.spent_usd ?? ""}`);
  const loadRuns = useCallback(() => listRuns(eventId ?? 0), [eventId]);
  const runs = useAnswer(eventId === null ? null : loadRuns, version);

  // The next start sends these agents and documents, and nothing else. The price is for them.
  const defaults = useDefaultAgents();
  const agents: Agent[] = run ? run.agents.map(plain) : (draft ?? defaults);
  const readBefore = run ? sent[run.id] : undefined;
  const documents = run
    ? (readBefore?.documents ?? NO_DOCUMENTS)
    : ((eventId !== null && papers[eventId]) || NO_DOCUMENTS);
  /** The page shows what the next run would get: a draft, or a run whose documents it has */
  const prepared = !run || (!running && documents.length > 0);
  const sizes = useMemo(() => documents.map(sizeOf), [documents]);
  const { check, checkAgain } = useDraftCheck(
    prepared ? draftOf(eventId, agents) : null,
    sizes,
    budget.data?.limit_usd ?? null,
    `${visits} ${budget.data?.left_usd ?? ""}`,
  );
  const hurdles = hurdlesOf({ agents, documents, budget: budget.data, check });

  const tell = (...news: Message[]) => {
    setLog((before) => [...before, ...news]);
  };

  function report(text: string) {
    setProblem(text);
    tell(message("problem", text));
  }

  /** Back to a draft. What the chat said about the run stays readable. */
  function leaveRun(shown: Run | null) {
    if (!shown) return;
    const notes = narrate(shown, true).map((note): Message => ({ ...note, from: "app" }));
    setLog((before) => [...before, ...notes.filter((n) => !before.some((m) => m.id === n.id))]);
  }

  /** Every change of event, draft or run goes through here. */
  function show(next: Place, agents: Agent[] | null = draft) {
    changes.current += 1;
    leaveRun(run);
    setProblem(null);
    setDraft(agents);
    setPlace(next);
  }

  function edit(next: Agent[]) {
    if (!busy && !running) show({ event: eventId, run: null }, next);
  }

  function chooseEvent(id: number) {
    if (!busy) show({ event: id, run: null }, agents);
  }

  function openRun(id: number) {
    if (!busy) show({ event: eventId, run: id });
  }

  const wentWrong = (error: unknown) => `That did not work. ${sentence(messageOf(error))}`;

  async function send(text: string) {
    if (busy || asking || running || loading) return;
    const before = changes.current;
    setAsking(true);
    leaveRun(run);
    tell(message("me", text));
    try {
      const answer = await sendChat(text, draftOf(eventId, agents), sizes);
      if (changes.current === before) {
        tell(message("app", replyOf(answer, answer.event?.id === eventId)));
        show({ event: answer.draft.event_id ?? null, run: null }, answer.draft.lineup.agents);
      } else {
        tell(message("app", TOO_LATE));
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

  /** The API names an address of its own when there is no monthly budget. This page has a button. */
  async function explain(error: unknown, lineup: Agent[]): Promise<string> {
    if (error instanceof ApiError && error.message.includes(SET_BUDGET)) {
      const month = await showBudget().catch(() => null);
      const own = month && budgetHurdle(lineup, month);
      if (own) return own;
    }
    return wentWrong(error);
  }

  /** The run may be on although the start got no answer, so look before it can be repeated. */
  async function recover(event: number, newest: number | null) {
    const gone = page.current?.signal;
    if (!gone) return;
    report("The answer got lost. Checking whether the run has started all the same.");
    const found = await findLostRun(event, newest, gone);
    if (gone.aborted) return;
    runs.reload();
    if (found === "none") {
      report("The answer got lost, and no new run has shown up. You can start it again.");
    } else if (found === "unknown") {
      report("The answer got lost. The run may have started all the same.");
    } else {
      // With the run at hand, the page goes from the draft to the run without a gap.
      const run = await showRun(found.id, gone).catch(() => null);
      if (run) take(run);
      setProblem(null);
      const when = showWhen(found.started_at);
      tell(message("app", `The answer got lost, but this run is there. It started ${when}.`));
      setPlace({ event, run: found.id });
    }
  }

  async function start() {
    if (busy || eventId === null || !prepared || hurdles.length > 0) return;
    const lineup = inOrder(agents);
    const known = [run?.id ?? 0, ...(runs.data ?? []).map((r) => r.id)];
    const newest = runs.data ? Math.max(...known) : null;
    changes.current += 1;
    setBusy(true);
    setProblem(null);
    leaveRun(run);
    try {
      const started = await startRun(eventId, describe(lineup), lineup, documents);
      setDraft(lineup);
      setSent((all) => ({ ...all, [started.run.id]: { documents, leftOut: started.leftOut } }));
      take(started.run);
      setPlace({ event: eventId, run: started.run.id });
    } catch (error) {
      if (error instanceof ApiError && error.lost) await recover(eventId, newest);
      else report(await explain(error, lineup));
      // What the page knew was out of date.
      if (error instanceof ApiError && error.status === 409) {
        checkAgain();
        budget.reload();
      }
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

  const setDocuments = (next: NewDocument[]) => {
    if (eventId !== null && !busy && !run) setPapers((all) => ({ ...all, [eventId]: next }));
  };

  return {
    ...following,
    loading,
    runId: place.run,
    running,
    events: ahead,
    event,
    /** The API refuses to forecast a report that is out. */
    ahead: ahead.data !== null && !isPast,
    past: event !== null && isPast,
    /** Null unless no report is ahead */
    companies: companies.data,
    eventId,
    runs: runs.data ?? [],
    agents,
    /** Those of the draft, or those that the run on the screen has read */
    documents: run ? run.documents : documents,
    leftOut: readBefore?.leftOut ?? [],
    log,
    busy,
    asking,
    problem,
    prepared,
    hurdles,
    check,
    stored: storedOf(figuresOf(check)),
    checkAgain,
    budget,
    edit,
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
