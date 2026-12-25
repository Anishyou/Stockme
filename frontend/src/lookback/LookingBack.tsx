import { useRef } from "react";
import type { LookBacks, Question } from "../api/types";
import type { Version } from "../reports/versions";
import { Trouble } from "../ui/Trouble";
import { AskAgain, AskForOne } from "./Ask";
import { Explanation, Failed } from "./Explanation";
import css from "./LookingBack.module.css";
import { useLookBacks } from "./useLookBacks";
import { TITLES } from "./words";

const ORDER: Question[] = ["eps_beat", "beats_index", "closes_above"];

/**
 * Why the forecast on this page was right or wrong, once that is known. It asks for itself, so
 * the rest of the page does not wait for it. Nothing in here ever reaches an agent of a run.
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
    return own && counting && hasSomething(own) ? { own, agents: counting.run.agents } : [];
  });
  if (found.length === 0 && !error) return null;
  return (
    <section aria-label="Looking back" className={css.section}>
      <div className={css.card}>
        <div className={css.head}>
          <h2>Looking back</h2>
          <p className={css.quiet}>
            One agent explains why it turned out as it did. It knows the result, so nothing it writes
            ever reaches an agent that makes forecasts.
          </p>
        </div>
        {error && <Trouble what="The explanation" error={error} old={data !== null} onRetry={reload} />}
        <div className={css.parts}>
          {found.map(({ own, agents }) => (
            <Part
              key={own.forecast_id}
              own={own}
              models={agents.filter(({ role }) => role === "judge").map(({ model }) => model)}
              title={found.length > 1 ? TITLES[own.question] : null}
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
  title: string | null;
  onNews: () => void;
}) {
  const { running, newest, failed, earlier, call, cannot } = own;
  const part = useRef<HTMLDivElement>(null);
  // The button goes away once it has done its work.
  const waitHere = () => part.current?.focus();
  return (
    <div ref={part} tabIndex={-1} className={css.part}>
      {title && <h3>{title}</h3>}
      {/* Always there, so that a screen reader hears when it begins and when it ends. */}
      <div role="status">
        {running && (
          <p className={css.busy}>
            <span aria-hidden="true" className={css.dot} />
            An agent is looking back. This can take a few minutes.
          </p>
        )}
      </div>
      {failed && !running && <Failed one={failed} />}
      {newest && <Explanation one={newest} />}
      {!running &&
        (call === null ? (
          cannot && <p className={css.quiet}>{cannot}.</p>
        ) : newest ? (
          <AskAgain own={own} models={models} onStarted={waitHere} onNews={onNews} />
        ) : (
          <AskForOne own={own} models={models} onStarted={waitHere} onNews={onNews} />
        ))}
      {earlier.length > 0 && (
        <details className={css.more}>
          <summary>Earlier ones ({earlier.length})</summary>
          <div className={css.earlier}>
            {earlier.map((one) => (
              <Explanation key={one.id} one={one} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
