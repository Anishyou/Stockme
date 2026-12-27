import type { Causes as Found, InCommon, WrongCall } from "../api/types";
import { showDay } from "../lib/dates";
import { chanceText } from "../lib/decimal";
import { count } from "../lib/words";
import { questionLink } from "../prices/address";
import { reportLink } from "../reports/address";
import { IdeaCard } from "./IdeaCard";
import css from "./InLab.module.css";
import { ASKED } from "./words";

/** Worth testing first, dropped last. That is all that a decision does. */
const ORDER = { worth_testing: 0, undecided: 1, dropped: 2 };

export function Causes({
  causes: { wrong_calls: calls, is_enough: isEnough, causes, kept },
  enough,
  onNews,
}: {
  causes: Found;
  enough: InCommon["enough"];
  onNews: () => void;
}) {
  const hasIdeas = kept.length > 0 || causes.some((cause) => cause.calls.some(({ idea }) => idea));
  return (
    <div className={css.causes}>
      {calls === 0 && (
        <p>
          No wrong call has been looked back on yet. Open a forecast that has its result and press
          “Look back”.
        </p>
      )}
      {calls > 0 && !isEnough && (
        <p className={css.few}>
          <strong>Too few to see a pattern.</strong> {count(calls, "wrong call")}{" "}
          {calls === 1 ? "has" : "have"} been looked back on, and it takes at least {enough}.
        </p>
      )}
      {hasIdeas && (
        <p className={css.lead}>
          <strong>The ideas change nothing by themselves.</strong> “Worth testing” and “Drop” only sort this list.
          To try one out, mark it as worth testing and press “Test this idea”: you write the instruction,
          and it makes a new team beside the old one.
        </p>
      )}
      {causes.length > 0 && (
        <ul className={css.list}>
          {causes.map(({ cause, text, calls: own }) => (
            <li key={cause} className={css.cause}>
              <h3>{text}</h3>
              <p className={css.share}>
                Named in {own.length} of {count(calls, "wrong call")}
                {isEnough && (
                  <span aria-hidden="true" className={css.bar}>
                    <span style={{ width: `${(100 * own.length) / calls}%` }} />
                  </span>
                )}
              </p>
              <Ideas calls={own} onNews={onNews} />
              <details className={css.calls}>
                <summary>{own.length === 1 ? "The forecast" : `The ${own.length} forecasts`}</summary>
                <ul>
                  {own.map((call) => (
                    <li key={`${call.run_id} ${call.question}`}>
                      <CallLink call={call} />
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          ))}
        </ul>
      )}
      {kept.length > 0 && (
        <div className={css.cause}>
          <h3>Ideas you decided on, from answers that were replaced since</h3>
          <Ideas calls={kept} />
        </div>
      )}
    </div>
  );
}

/** Without `onNews`, a card stays where it is after an “Undo”, although the next visit no longer
 * shows it. */
function Ideas({ calls, onNews }: { calls: WrongCall[]; onNews?: (() => void) | undefined }) {
  const found = calls
    .flatMap(({ idea, ...call }) => (idea ? [{ idea, call }] : []))
    .sort((a, b) => ORDER[a.idea.decision] - ORDER[b.idea.decision]);
  if (found.length === 0) return null;
  return (
    <ul className={css.ideas}>
      {found.map(({ idea, call }) => (
        <li key={idea.look_back_id}>
          <IdeaCard idea={idea} team={parseInt(call.version)} from={<FromLink call={call} />} onNews={onNews} />
        </li>
      ))}
    </ul>
  );
}

type Called = Omit<WrongCall, "idea">;

const isPrice = ({ question }: Called) => question === "closes_above";

/** "Siemens, 2027-Q1" or "Siemens, close of 5 Jan 2027" */
const nameOf = (call: Called) =>
  `${call.company}, ${isPrice(call) ? `close of ${showDay(call.about)}` : call.about}`;

/** With the team, since the page can show another one */
const linkTo = (call: Called) =>
  isPrice(call) ? questionLink(call.subject_id, call.version) : reportLink(call.subject_id, call.version);

const FromLink = ({ call }: { call: Called }) => (
  <>
    <a href={linkTo(call)}>{nameOf(call)}</a>, “{ASKED[call.question]}”
  </>
);

const CallLink = ({ call }: { call: Called }) => (
  <>
    <a href={linkTo(call)}>{nameOf(call)}</a>
    <span>
      {" "}
      {chanceText(call.chance)} for “{ASKED[call.question]}”
    </span>
  </>
);
