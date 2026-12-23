import { useEffect, useMemo, useState } from "react";
import { showBudget } from "../api/budget";
import { sendChat } from "../api/chat";
import { ApiError, messageOf } from "../api/request";
import { cancelRun, listEvents, startRun } from "../api/runs";
import type { Agent, NewDocument, Run } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { readAddress, writeAddress, type Place } from "./address";
import type { Message } from "./Chat";
import { describe, inOrder, setCount } from "./lineup";
import { narrate } from "./progress";
import { DOCUMENTS_REQUIRED } from "./settings";
import { useDefaultAgents, useDraftCheck } from "./useDraftCheck";
import { useRun } from "./useRun";

const HELLO: Message = {
  id: "hello",
  from: "app",
  text: "Pick a company, or tell me what to research. Nothing starts until you press start.",
};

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
  const [log, setLog] = useState<Message[]>([HELLO]);
  const [busy, setBusy] = useState(false);
  const following = useRun(place.run);
  const { run, take } = following;

  useEffect(() => {
    writeAddress(place);
  }, [place]);

  const version = `${place.run ?? ""} ${run?.status ?? ""}`;
  const ahead = useAnswer(upcomingEvents);
  const eventId = run?.event_id ?? place.event;
  // A run of the past can be opened by its address, but its event is not ahead any more.
  const isPast = ahead.data !== null && !ahead.data.some((e) => e.id === eventId);
  const past = useAnswer(eventId !== null && isPast ? allEvents : null);
  const event = [...(ahead.data ?? []), ...(past.data ?? [])].find((e) => e.id === eventId) ?? null;
  const budget = useAnswer(showBudget, version);


  const documents = (eventId !== null && papers[eventId]) || NO_DOCUMENTS;
  const sizes = useMemo(() => documents.map(sizeOf), [documents]);
  const defaults = useDefaultAgents();
  const agents: Agent[] = run ? run.agents.map(plain) : (draft ?? defaults);
  const { check, checking } = useDraftCheck(run ? null : draftOf(eventId, agents), sizes);

  const tell = (...news: Message[]) => {
    setLog((before) => [...before, ...news]);
  };

  /** Back to a draft. What the chat said about the run stays readable. */
  function leaveRun(shown: Run | null) {
    if (!shown) return;
    const notes = narrate(shown, true).map((note): Message => ({ ...note, from: "app" }));
    setLog((before) => [...before, ...notes.filter((n) => !before.some((m) => m.id === n.id))]);
  }

  function edit(next: Agent[]) {
    if (run?.status === "running") return;
    leaveRun(run);
    setDraft(next);
    setPlace({ event: eventId, run: null });
  }

  function chooseEvent(id: number) {
    leaveRun(run);
    setDraft(agents);
    setPlace({ event: id, run: null });
  }

  function openRun(id: number) {
    leaveRun(run);
    setPlace({ event: eventId, run: id });
  }

  async function send(text: string) {
    leaveRun(run);
    tell(message("me", text));
    try {
      const answer = await sendChat(text, draftOf(eventId, agents), sizes);
      tell(message("app", answer.reply));
      setDraft(answer.draft.lineup.agents);
      setPlace({ event: answer.draft.event_id ?? null, run: null });
    } catch (error) {
      tell(
        error instanceof ApiError && error.unknownAddress
          ? message("app", "This server has no chat yet. Click a step to change the lineup.")
          : message("problem", messageOf(error)),
      );
    }
  }

  async function start() {
    if (busy || eventId === null) return;
    setBusy(true);
    leaveRun(run);
    const lineup = inOrder(agents);
    try {
      const started = await startRun(eventId, describe(lineup), lineup, documents);
      setDraft(lineup);
      take(started);
      setPlace({ event: eventId, run: started.id });
    } catch (error) {
      const lost = error instanceof ApiError && error.status === 0;
      tell(
        message(
          "problem",
          lost
            ? `${error.message} The run may have started all the same, so look at the runs of this event before you try again.`
            : messageOf(error),
        ),
      );
    }
    setBusy(false);
  }

  async function cancel() {
    if (busy || !run) return;
    setBusy(true);
    try {
      take(await cancelRun(run.id));
    } catch (error) {
      tell(message("problem", messageOf(error)));
    }
    setBusy(false);
  }

  const setDocuments = (next: NewDocument[]) => {
    if (eventId !== null) setPapers((before) => ({ ...before, [eventId]: next }));
  };

  return {
    ...following,
    /** The address names a run that has not arrived yet */
    loading: place.run !== null && !run && !following.missing,
    runId: place.run,
    version,
    events: ahead,
    event,
    /** The API refuses to forecast a report that is out. */
    ahead: ahead.data !== null && !isPast,
    eventId,
    agents,
    documents,
    needsDocuments: DOCUMENTS_REQUIRED && documents.length === 0,
    log,
    busy,
    /** What the service says about this draft: its cost, and whether it can start */
    check,
    checking,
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
