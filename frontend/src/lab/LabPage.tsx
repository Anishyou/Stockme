import { useEffect, useMemo, useRef, type MouseEvent } from "react";
import { isSameTopic } from "../api/lab";
import { listSources } from "../api/reports";
import { sentence } from "../lib/words";
import { useAnswer } from "../lib/useAnswer";
import { arrivalOf, type Arrival } from "../prices/arrival";
import { InLab } from "../lookback/InLab";
import { Header } from "../ui/Header";
import { TestBand } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import type { Question } from "../api/types";
import type { Place } from "./address";
import { Beginning } from "./Beginning";
import { Beside } from "./Beside";
import { Calibration } from "./Calibration";
import { Compare } from "./Compare";
import { ErrorChart } from "./ErrorChart";
import css from "./LabPage.module.css";
import { LeftOut } from "./LeftOut";
import { OTHER, type Lab } from "./loadLab";
import { Models } from "./Models";
import { Names } from "./Names";
import { termsOf } from "./terms";
import { Tests } from "./Tests";
import { TopicChoice } from "./TopicChoice";
import { useLab } from "./useLab";
import {
  QUESTIONS,
  forecasts,
  leftOut,
  leftOutOf,
  nameVersions,
  obstacle,
  summarise,
  type MadeUp,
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
        ? { headline: "The Lab cannot be shown", text: "" }
        : { headline: "Loading the results", text: `Question: ${QUESTIONS[place.question]}` };
  const sameQuestion = lab !== null && isSameTopic(lab.topic, place);

  const prices = useAnswer(place.question === "closes_above" ? listSources : null).data;
  const shown = lab && sameQuestion ? [lab.first, lab.second].filter((one) => one !== null) : [];

  return (
    <div className={css.page}>
      <Header current="Lab" />
      <TestBand text={testOf(shown.map(({ version }) => names.get(version)?.madeUp ?? "unknown"))} />
      <main className={css.main} aria-busy={waiting && !error}>
        <div className={css.top}>
          <div className={`${css.title ?? ""} ${waiting && !error ? (css.loading ?? "") : ""}`} aria-live="polite">
            <h1 ref={title} tabIndex={-1}>
              {headline}
            </h1>
            {text && <p className={css.lead}>{text}</p>}
            {lab && !waiting && lab.first && (
              <p className={css.lead}>
                The error says how far the chances were from what happened: 0 is perfect, 0.25 is a coin
                flip. The page of a question says it in points: 38 points short of a sure yes is an error
                of 0.38 × 0.38, so 0.14.
              </p>
            )}
            {lab && !waiting && <Doubts lab={lab} place={place} />}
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
        {error && <Trouble error={error} old={lab !== null} onRetry={reload} />}
        {lab && (
          <div
            className={`${css.parts ?? ""} ${waiting ? (css.waiting ?? "") : ""}`}
            // Their place is kept, so that the page does not jump.
            style={sameQuestion ? undefined : { visibility: "hidden" }}
          >
            <Parts arrival={arrivalOf(prices)} lab={lab} names={names} place={place} choose={choose} reload={reload} />
          </div>
        )}
        <InLab ready={lab !== null || error !== null} />
        <Tests topic={place} terms={termsOf(place)} />
      </main>
    </div>
  );
}

/** For the band, about the versions that the page compares */
function testOf(shown: MadeUp[]): string | null {
  if (shown.length > 0 && shown.every((one) => one === "all")) {
    return "These agents are fake and make up every answer.";
  }
  return shown.some((one) => one === "all" || one === "some")
    ? `Fake agents made up answers of ${shown.length > 1 ? "at least one of these versions" : "this version"}, so this is no track record.`
    : null;
}

/** What has to be said right below the headline, because it changes what that is worth. */
function Doubts({ lab, place }: { lab: Lab; place: Place }) {
  const { first, second, search, unknown, lineups } = lab;
  const shown = [first, second].filter((version) => version !== null);
  return (
    <>
      {lineups.problem !== null && (
        <p className={css.lead}>
          Whether fake agents made up these answers could not be checked.{" "}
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
  arrival,
  lab,
  names,
  place,
  choose,
  reload,
}: {
  arrival: Arrival;
  lab: Lab;
  names: Map<string, Named>;
  place: Place;
  choose: (change: Partial<Place>) => void;
  reload: () => void;
}) {
  const { topic, scoreboard, first, second, duel, beside, calibrations, everyone } = lab;
  const { versions } = scoreboard;
  const terms = termsOf(topic);
  const scored = versions.some((version) => version.events > 0);
  if (!first || !scored) {
    return (
      <>
        <Beginning terms={terms} arrival={arrival} />
        {versions.some((version) => leftOutOf(version) > 0) && (
          <LeftOut versions={versions} names={names} terms={terms} arrival={arrival} />
        )}
      </>
    );
  }
  return (
    <>
      {beside && (
        <Beside
          beside={beside}
          named={names.get(first.version)}
          hasOthers={versions.length > 1}
          terms={terms}
          onRetry={reload}
        />
      )}
      {versions.length > 1 && (
        <Compare
          versions={versions}
          names={names}
          first={first}
          second={second}
          duel={duel}
          passedOver={lab.passedOver}
          droppedOver={lab.droppedOver}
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
      <div className={css.grid}>
        <Models
          topic={topic}
          everyone={everyone}
          wanted={place.models}
          hasInstructed={versions.some((version) => version.made_from)}
          onRetry={reload}
          onChoose={(models) => {
            choose({ models });
          }}
        />
        <LeftOut versions={versions} names={names} terms={terms} arrival={arrival} />
      </div>
    </>
  );
}
