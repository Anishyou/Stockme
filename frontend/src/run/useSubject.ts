import { useCallback, useState } from "react";
import { refusedOf, showPriceQuestion } from "../api/prices";
import { listAllCompanies } from "../api/reports";
import { listEvents } from "../api/runs";
import type { PriceQuestion, PriceTerms, Run, SubjectKind } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { useHasPassed } from "../lib/useHasPassed";
import { usePreview } from "../prices/usePreview";
import type { Place } from "./address";

const upcomingEvents = () => listEvents(true);
const allEvents = () => listEvents(false);

/**
 * What the agents forecast: a report, a question about a share that is stored, or one that would
 * be asked. Choosing never stores anything. If the same question is there already, it is found.
 */
export function useSubject(place: Place, run: Run | null, visits: string) {
  // An address can name only the run. Then the run says what it is about.
  const kind: SubjectKind = run?.kind ?? place.kind;
  const isPrice = kind === "price";
  const named = run?.event_id ?? place.event;

  const companies = useAnswer(listAllCompanies, visits);
  const wanted =
    named === null ? (companies.data?.find((one) => one.id === place.company) ?? null) : null;

  // A share: what the question would say, or the number of the same one that is stored
  const preview = usePreview(
    isPrice ? wanted : null,
    isPrice && wanted ? { horizon: place.horizon } : null,
  );
  /** Terms that the service does not accept any more */
  const [old, setOld] = useState<PriceTerms | null>(null);
  const refused = refusedOf(preview.error);
  const same = refused?.code === "asked_already" ? refused.question_id : null;

  // A report. The next one of the company, if somebody chose only that.
  const ahead = useAnswer(upcomingEvents, visits);
  const next = isPrice ? undefined : ahead.data?.find((e) => e.company.id === wanted?.id);

  const eventId = named ?? (isPrice ? same : (next?.id ?? null));
  // A run of the past can be opened by its address, but its event is not ahead any more.
  const isOut = !isPrice && eventId !== null && ahead.data !== null && !ahead.data.some((e) => e.id === eventId);
  const past = useAnswer(isOut ? allEvents : null);
  const event = isPrice
    ? null
    : ([...(ahead.data ?? []), ...(past.data ?? [])].find((e) => e.id === eventId) ?? null);

  const load = useCallback(() => showPriceQuestion(eventId ?? 0), [eventId]);
  const asked = useAnswer(isPrice && eventId !== null ? load : null, visits);
  /** The one that was stored a moment ago, so that the page need not load it first */
  const [stored, setStored] = useState<PriceQuestion | null>(null);
  const question = asked.data ?? (isPrice && stored?.id === eventId ? stored : null);
  const terms =
    eventId === null && isPrice && wanted && preview.data !== old && !preview.error ? preview.data : null;
  const isLate = useHasPassed(question?.lock_before, visits, question);
  const isClosed = useHasPassed(question?.closes_at, visits, question);

  return {
    kind,
    eventId,
    companies,
    company: event?.company ?? question?.company ?? wanted,
    ahead,
    event,
    /** A question that is stored */
    question,
    questionError: asked.error,
    /** What a new question would say. Nothing of it is stored. */
    terms,
    /** Why there is no question to ask, and none that is stored */
    refusal: eventId === null && isPrice && wanted ? preview.error : null,
    isPast: isPrice ? isLate : isOut,
    /** The report is out, or the day of the question is over. */
    isOver: isPrice ? isClosed || question?.result != null : isOut,
    /** The address names a report that does not exist. */
    noReport:
      // The list holds no more than 500, so with that many it cannot be told.
      isOut && !event && (past.data?.length ?? 500) < 500,
    /** Without one of these there is nothing to forecast, or nothing to choose from. */
    trouble:
      (isPrice
        ? eventId !== null && asked.error?.status !== 404
          ? asked.error
          : null
        : (ahead.error ?? past.error)) ?? (named === null ? companies.error : null),
    setStored,
    /** Asks again what the question would say. The terms so far do not hold any more. */
    lookAgain: (gone: PriceTerms | null) => {
      setOld(gone);
      preview.reload();
    },
    reload: () => {
      companies.reload();
      preview.reload();
      ahead.reload();
      past.reload();
      asked.reload();
    },
    /** Only what the page knew about the report or the question */
    reloadFacts: () => {
      if (isPrice) asked.reload();
      else ahead.reload();
    },
  };
}
