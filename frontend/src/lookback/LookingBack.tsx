import { useEffect, useRef, useState } from "react";
import type { LookBack, LookBacks, Question } from "../api/types";
import { withModelNames } from "../lib/models";
import { sentence } from "../lib/words";
import type { Version } from "../reports/versions";
import { Trouble } from "../ui/Trouble";
import { AskAgain, AskForOne } from "./Ask";
import { Explanation, Failed } from "./Explanation";
import css from "./LookingBack.module.css";
import { useLookBacks } from "./useLookBacks";
import { IN_LAB, TESTS_IN_LAB, TITLES, verdictOf } from "./words";

const ORDER: Question[] = ["eps_beat", "beats_index", "closes_above"];

/**
 * Why the forecast on this page was right or wrong, once that is known. It asks for itself, so
 * the rest of the page does not wait for it. Nothing in here reaches an agent of a run by itself.
 */
export function LookingBack({
  id,
  version,
  news,
}: {
  /** The report or price question */
  id: number;
  version: Version;
  /** Another value means that there may be a new result. */
  news: string;
}) {
  const { data, error, reload } = useLookBacks(id, news);
  // A service from before this has nothing to say, which is no fault.
  if (error?.unknownAddress) return null;
  const found = ORDER.flatMap((question) => {
    const counting = version.counting[question];
    const own = data?.find((one) => one.run_id === counting?.run.id && one.question === question);
    return own && counting ? { own, counting } : [];
  });
  // One without a result yet only says so beside another one that has something to say.
  const hasAny = found.some(({ own }) => hasSomething(own));
  if (!hasAny && !error) return null;
  return (
    <section aria-label="Looking back" className={css.section}>
      <div className={css.card}>
        <div className={css.head}>
          <h2>Looking back</h2>
          <p className={css.quiet}>
            One agent explains why it turned out as it did. It knows the result, so nothing it writes
            reaches an agent that makes forecasts, unless you save it as an instruction of your own.
          </p>
        </div>
        {error && <Trouble what="The explanation" error={error} old={data !== null} onRetry={reload} />}
        <div className={css.parts}>
          {hasAny &&
            found.map(({ own, counting: { run, forecast } }) => (
              <Part
                key={own.forecast_id}
                own={own}
                models={run.agents.filter(({ role }) => role === "judge").map(({ model }) => model)}
                title={
                  own.call === null
                    ? TITLES[own.question]
                    : `${TITLES[own.question]}: ${verdictOf(own.call, forecast.median)}`
                }
                onNews={reload}
              />
            ))}
        </div>
      </div>
    </section>
  );
}

const hasSomething = ({ call, running, earlier }: LookBacks) =>
  call !== null || running !== null || earlier.length > 0;

/** One forecast. With both answers about a report there are two, side by side. */
function Part({
  own,
  models,
  title,
  onNews,
}: {
  own: LookBacks;
  /** Those of its judges */
  models: string[];
  title: string;
  onNews: () => void;
}) {
  const { running, newest, failed, earlier, call, cannot } = own;
  const part = useRef<HTMLDivElement>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const isRunning = running !== null;
  const [wasRunning, setWasRunning] = useState(isRunning);
  if (wasRunning !== isRunning) {
    setWasRunning(isRunning);
    if (!isRunning) setRefused(null); // "Somebody else is looking back" is over with it.
  }
  // One from elsewhere took the button away. Whoever pressed it stays here with the reason.
  useEffect(() => {
    if (isRunning && refused !== null) part.current?.focus();
  }, [isRunning, refused]);
  // The button goes away once it has done its work.
  const waitHere = () => part.current?.focus();
  const asking = { own, models, onStarted: waitHere, onRefused: setRefused, onNews };
  return (
    <div ref={part} tabIndex={-1} className={css.part}>
      <h3>{title}</h3>
      {refused !== null && (
        <p role="alert" className={css.failed}>
          {sentence(withModelNames(refused))}
        </p>
      )}
      {/* Always there, so that a screen reader hears when it begins and when it ends. */}
      <div role="status">
        {running && (
          <p className={css.busy}>
            <span aria-hidden="true" className={css.dot} />
            An agent is looking back. This can take a few minutes. You can leave this page.
          </p>
        )}
      </div>
      {failed && !running && <Failed one={failed} />}
      {newest && <Explanation one={newest} lab={`/lab#${newest.made_up || own.made_up ? TESTS_IN_LAB : IN_LAB}`} />}
      {!running &&
        (call === null ? (
          cannot && <p className={css.quiet}>{cannot}.</p>
        ) : newest ? (
          <AskAgain {...asking} />
        ) : (
          <AskForOne {...asking} />
        ))}
      {earlier.length > 0 && (
        <details className={css.more}>
          <summary>Earlier answers ({earlier.length})</summary>
          <div className={css.earlier}>
            {earlier.map((one) => (
              <Explanation key={one.id} one={one} replaced={whyReplaced(one, newest)} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function whyReplaced(one: LookBack, newest: LookBack | null): string {
  if (one.about_earlier_result) return "This was about the result before it was corrected. It no longer counts.";
  return newest && one.id > newest.id
    ? "By a test model, which never replaces a real one."
    : "Replaced by a newer answer.";
}
