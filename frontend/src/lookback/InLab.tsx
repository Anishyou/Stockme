import { useEffect, useRef } from "react";
import { showInCommon } from "../api/lookingBack";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { count } from "../lib/words";
import { Trouble } from "../ui/Trouble";
import { ByItself } from "./ByItself";
import { Causes } from "./Causes";
import css from "./InLab.module.css";
import { IN_LAB, TESTS_IN_LAB } from "./words";

/** Which causes repeat, with the ideas for them, and whether new results come here by themselves */
export function InLab({
  ready,
}: {
  /** The parts above have their height, so that somebody who was sent here stays here. */
  ready: boolean;
}) {
  const { data, error, reload } = useAnswer(showInCommon, String(useVisits()));
  const section = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const tests = useRef<HTMLDetailsElement>(null);
  const isLoaded = data !== null;
  useEffect(() => {
    if (!ready || !isLoaded) return;
    const { hash } = window.location;
    const wantsTests = hash === `#${TESTS_IN_LAB}`;
    if (wantsTests && tests.current) {
      tests.current.open = true;
      tests.current.scrollIntoView();
      // The next Tab goes on from here, and not from the top of the page.
      tests.current.querySelector("summary")?.focus({ preventScroll: true });
    } else if (wantsTests || hash === `#${IN_LAB}`) {
      section.current?.scrollIntoView();
      heading.current?.focus({ preventScroll: true });
    }
  }, [ready, isLoaded]);

  // A service from before this has nothing to say, which is no fault.
  if (error?.unknownAddress || (!data && !error)) return null;
  const hasTests = data !== null && (data.made_up.wrong_calls > 0 || data.made_up.kept.length > 0);
  return (
    <>
      <section id={IN_LAB} ref={section} aria-labelledby={`${IN_LAB}-title`} className={css.section}>
        <div>
          <h2 ref={heading} tabIndex={-1} id={`${IN_LAB}-title`}>What our wrong calls have in common</h2>
          <p className={css.lead}>
            After a result, one agent looks back on the forecast and names one cause. This counts
            every wrong call it looked back on, whatever is chosen at the top of this page.
          </p>
        </div>
        {error && <Trouble what="The causes" error={error} old={isLoaded} onRetry={reload} />}
        {data && <Causes causes={data.real} enough={data.enough} onNews={reload} />}
        {hasTests && (
          <details id={TESTS_IN_LAB} ref={tests} className={css.tests}>
            <summary>Tests with made-up answers ({count(data.made_up.wrong_calls, "wrong call")})</summary>
            <Causes causes={data.made_up} enough={data.enough} onNews={reload} />
          </details>
        )}
      </section>
      <ByItself />
    </>
  );
}
