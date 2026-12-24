import { useEffect, useMemo, useRef, type MouseEvent } from "react";
import { isSameTopic } from "../api/lab";
import { sentence } from "../lib/words";
import { Header } from "../ui/Header";
import type { Question } from "../api/types";
import type { Place } from "./address";
import { Beginning } from "./Beginning";
import { Calibration } from "./Calibration";
import { Compare } from "./Compare";
import { ErrorChart } from "./ErrorChart";
import css from "./LabPage.module.css";
import { LeftOut } from "./LeftOut";
import { OTHER, type Lab } from "./loadLab";
import { Models } from "./Models";
import { Names } from "./Names";
import { termsOf } from "./terms";
import { TopicChoice } from "./TopicChoice";
import { useLab } from "./useLab";
import {
  MADE_UP,
  QUESTIONS,
  forecasts,
  leftOut,
  nameVersions,
  obstacle,
  summarise,
  type Named,
} from "./words";

export function LabPage() {
  const { place, choose, lab, waiting, error, reload } = useLab();
  const title = useRef<HTMLHeadingElement>(null);
  const names = useMemo(
    () => nameVersions(lab?.scoreboard.versions ?? [], lab?.lineups.data ?? []),
    [lab],
  );
  useEffect(() => {
    document.title = "Lab, Stockme";
  }, []);

  // What was found for another choice must not read as the answer to this one, so the words go
  // at once. The charts stay, but only as long as they are about the question that is asked.
  const { headline, text } =
    lab && !waiting
      ? summarise(lab, names)
      : error
        ? { headline: "The Lab cannot be shown", text: error.message }
        : { headline: "Loading the results", text: `Question: ${QUESTIONS[place.question]}` };
  const sameQuestion = lab !== null && isSameTopic(lab.topic, place);

  return (
    <div className={css.page}>
      <Header current="Lab" />
      <main className={css.main} aria-busy={waiting && !error}>
        <div className={css.top}>
          <div className={`${css.title ?? ""} ${waiting ? (css.loading ?? "") : ""}`} aria-live="polite">
            <h1 ref={title} tabIndex={-1}>
              {headline}
            </h1>
            <p className={css.lead}>{text}</p>
            {lab && !waiting && <Doubts lab={lab} place={place} names={names} />}
          </div>
          <TopicChoice place={place} onChoose={choose} />
        </div>
        {lab && sameQuestion && (
          <Missing
            lab={lab}
            onSwitch={(question) => {
              choose({ question });
              // The button goes away with the old question.
              title.current?.focus();
            }}
          />
        )}
        {lab && error && (
          <p role="status" className={css.notice}>
            {error.lost
              ? "Connection lost. These are the last numbers that came, and this page keeps trying."
              : `These are the last numbers that came. New ones could not be loaded: ${sentence(error.message)}`}
          </p>
        )}
        {lab && (
          <div
            className={`${css.parts ?? ""} ${waiting ? (css.waiting ?? "") : ""}`}
            // Their place is kept, so that the page does not jump.
            style={sameQuestion ? undefined : { visibility: "hidden" }}
          >
            <Parts lab={lab} names={names} place={place} choose={choose} reload={reload} />
          </div>
        )}
      </main>
    </div>
  );
}

/** What has to be said right below the headline, because it changes what that is worth. */
function Doubts({ lab, place, names }: { lab: Lab; place: Place; names: Map<string, Named> }) {
  const { first, second, search, unknown, lineups } = lab;
  const shown = [first, second].filter((version) => version !== null);
  const fakes = shown.map((version) => names.get(version.version)?.madeUp ?? "unknown");
  return (
    <>
      {fakes.length > 0 && fakes.every((fake) => fake === "all") && (
        <p className={css.lead}>{MADE_UP.all}. This is a test, not a track record.</p>
      )}
      {fakes.some((fake) => fake === "all" || fake === "some") &&
        !fakes.every((fake) => fake === "all") && (
          <p className={css.lead}>
            Free test models made up answers for at least one of these versions, so this is a test.
          </p>
        )}
      {lineups.problem !== null && (
        <p className={css.lead}>
          Whether free test models made up these answers could not be checked.{" "}
          {sentence(lineups.problem)}
        </p>
      )}
      {search?.older && (
        <p className={css.lead}>
          The newest versions cannot be compared yet. These two are the newest that can.{" "}
          {search.newest && obstacle(search.newest, termsOf(lab.topic))}
        </p>
      )}
      {search?.gaveUp && (
        <p className={css.lead}>
          The newest versions cannot be compared with each other yet. Older ones may be, and you can
          choose them below.
        </p>
      )}
      {unknown.length > 0 && (
        <p className={css.lead}>
          The address names <Names all={unknown} />, but there is no such version.
          {shown.some((v) => v.version !== place.first && v.version !== place.second) &&
            " This page chose from the others instead."}
        </p>
      )}
    </>
  );
}

/**
 * Somebody has to act on these, so they do not only stand far below. Those of the other
 * question count as well, since nobody would look for them there.
 */
function Missing({ lab, onSwitch }: { lab: Lab; onSwitch: (question: Question) => void }) {
  const missing = leftOut(lab.scoreboard.versions, "result_missing");
  const { data, problem } = lab.missingElsewhere;
  const more = data ?? 0;
  const other = OTHER[lab.topic.question];
  // Closing prices come by themselves, so nobody has to act there.
  if (!other) return null;
  const unchecked =
    problem === null
      ? ""
      : `Whether results are missing for “${QUESTIONS[other]}” could not be checked. ${sentence(problem)}`;
  if (missing + more === 0) return unchecked ? <p className={css.notice}>{unchecked}</p> : null;

  // An address with a # would be one more step for the Back button, to the same page.
  function scroll(event: MouseEvent) {
    const part = document.getElementById("left-out");
    if (!part) return;
    event.preventDefault();
    part.scrollIntoView();
    part.focus({ preventScroll: true });
  }

  return (
    <p className={css.notice}>
      <strong>
        {missing > 0
          ? `${forecasts(missing)} without a result, although the report is out.`
          : `On the other question, ${forecasts(more)} without a result, although the report is out.`}
      </strong>{" "}
      {missing > 0 && more > 0 && `On the other question there ${more === 1 ? "is" : "are"} ${more} more. `}
      If only welcome results get recorded, the scores look too good. {unchecked}
      <span className={css.ways}>
        {missing > 0 && (
          <a href="#left-out" onClick={scroll}>
            See what is left out
          </a>
        )}
        {more > 0 && (
          <button
            type="button"
            onClick={() => {
              onSwitch(other);
            }}
          >
            Go to “{QUESTIONS[other]}”
          </button>
        )}
      </span>
    </p>
  );
}

function Parts({
  lab,
  names,
  place,
  choose,
  reload,
}: {
  lab: Lab;
  names: Map<string, Named>;
  place: Place;
  choose: (change: Partial<Place>) => void;
  reload: () => void;
}) {
  const { topic, scoreboard, first, second, duel, calibrations, everyone } = lab;
  const { versions } = scoreboard;
  const terms = termsOf(topic);
  const scored = versions.some((version) => version.events > 0);
  if (!first || !scored) {
    return (
      <>
        <Beginning terms={terms} />
        {versions.length > 0 && <LeftOut versions={versions} names={names} terms={terms} />}
      </>
    );
  }
  return (
    <>
      {versions.length > 1 && (
        <Compare
          versions={versions}
          names={names}
          first={first}
          second={second}
          duel={duel}
          terms={terms}
          wanted={place}
          onRetry={reload}
          onChoose={(one, two) => {
            choose({ first: one, second: two });
          }}
        />
      )}
      <div className={css.grid}>
        <ErrorChart versions={versions} names={names} first={first} second={second} terms={terms} />
        <Calibration reports={calibrations} names={names} onRetry={reload} />
      </div>
      <div className={css.wide}>
        <Models
          topic={topic}
          everyone={everyone}
          wanted={place.models}
          onRetry={reload}
          onChoose={(models) => {
            choose({ models });
          }}
        />
        <LeftOut versions={versions} names={names} terms={terms} />
      </div>
    </>
  );
}
