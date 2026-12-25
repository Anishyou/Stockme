import { useEffect, useRef } from "react";
import { showInCommon } from "../api/lookingBack";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { count } from "../lib/words";
import { Trouble } from "../ui/Trouble";
import { ByItself } from "./ByItself";
import { Causes } from "./Causes";
import css from "./InLab.module.css";
import { IN_LAB } from "./words";

/** Which causes repeat, with the ideas for them, and whether new results come here by themselves */
export function InLab({
  ready,
}: {
  /** The parts above have their height, so that somebody who was sent here stays here. */
  ready: boolean;
}) {
  const { data, error, reload } = useAnswer(showInCommon, String(useVisits()));
  const section = useRef<HTMLElement>(null);
  const isLoaded = data !== null;
  useEffect(() => {
    if (ready && isLoaded && window.location.hash === `#${IN_LAB}`) section.current?.scrollIntoView();
  }, [ready, isLoaded]);

  // A service from before this has nothing to say, which is no fault.
  if (error?.unknownAddress || (!data && !error)) return null;
  const tests = data?.made_up.wrong_calls ?? 0;
  return (
    <section id={IN_LAB} ref={section} aria-labelledby={`${IN_LAB}-title`} className={css.section}>
      <div>
        <h2 id={`${IN_LAB}-title`}>What our wrong calls have in common</h2>
        <p className={css.lead}>
          After a result, one agent looks back on the forecast and names one cause. These are the
          wrong calls it looked back on, over all questions and teams.
        </p>
      </div>
      {error && <Trouble what="The causes" error={error} old={isLoaded} onRetry={reload} />}
      {data && <Causes causes={data.real} enough={data.enough} onNews={reload} />}
      {data && tests > 0 && (
        <details className={css.tests}>
          <summary>Tests with made-up answers ({count(tests, "wrong call")})</summary>
          <Causes causes={data.made_up} enough={data.enough} onNews={reload} />
        </details>
      )}
      <ByItself />
    </section>
  );
}
