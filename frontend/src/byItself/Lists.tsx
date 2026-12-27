import type { DiaryEntry, Planned, RunStatus, SubjectKind } from "../api/types";
import { showMoment } from "../lib/dates";
import { useShowAll } from "../lib/useShowAll";
import { runLink } from "../run/address";
import { Button } from "../ui/Button";
import { State, type Tone } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import css from "./ByItself.module.css";
import { reasonText } from "./words";

/** A long list opens in parts. */
const FIRST = 5;

const nameOf = ({ company, period, one_model: alone }: Planned | DiaryEntry) => (
  <>
    <bdi>{company}</bdi>
    {period && `, ${period}`}
    {alone && <span className={css.alone}> One model alone</span>}
  </>
);

/** What comes next, and when */
export function Plan({ plan }: { plan: Planned[] }) {
  const { list, shown, isCut, showAll } = useShowAll(plan, FIRST);
  return (
    <div className={css.part}>
      <h3>Coming up</h3>
      {plan.length === 0 && <p className={css.quiet}>Nothing is planned.</p>}
      <ul ref={list}>
        {shown.map((one) => (
          <li key={`${String(one.company_id)} ${one.opens_at} ${String(one.one_model)}`} className={css.item}>
            <p className={css.name}>{nameOf(one)}</p>
            <p className={css.when}>{whenText(one)}</p>
            {one.in_the_way && (
              <p className={css.why}>
                <State tone="warn">Waiting</State> {reasonText(one.in_the_way.reason, one.in_the_way.text)}
              </p>
            )}
          </li>
        ))}
      </ul>
      {isCut && <Button onClick={showAll}>Show all {plan.length} that come up</Button>}
    </div>
  );
}

const whenText = ({ opens_at: opens, ends_at: ends }: Planned) =>
  new Date(opens) <= new Date()
    ? `Due now, and before ${showMoment(ends)}`
    : `Between ${showMoment(opens)} and ${showMoment(ends)}`;

const ENDED: Record<RunStatus, [Tone, string]> = {
  running: ["on", "At work"],
  done: ["good", "Locked"],
  failed: ["bad", "Failed"],
  cancelled: ["bad", "Cancelled"],
};

/** What has started by itself, and what was missed */
export function Diary({ kind, diary }: { kind: SubjectKind; diary: DiaryEntry[] }) {
  const { list, shown, isCut, showAll } = useShowAll(diary, FIRST);
  return (
    <div className={css.part}>
      <h3>The last five weeks</h3>
      {diary.length === 0 && <p className={css.quiet}>Nothing has started by itself yet, and nothing was missed.</p>}
      <ul ref={list}>
        {shown.map((one) => {
          const [tone, word] = one.status ? ENDED[one.status] : (["warn", "Missed"] as const);
          return (
            <li key={`${String(one.run_id)} ${String(one.company_id)} ${one.at}`} className={css.item}>
              <p className={css.name}>
                {one.run_id !== null && one.subject_id !== null ? (
                  <a href={runLink(kind, one.subject_id, one.run_id)}>{nameOf(one)}</a>
                ) : (
                  nameOf(one)
                )}
                {one.made_up && one.run_id !== null && (
                  <>
                    {" "}
                    <TestMark />
                  </>
                )}
              </p>
              <p className={css.when}>{showMoment(one.at)}</p>
              <p className={css.why}>
                <State tone={tone}>{word}</State>{" "}
                {one.missed_because && reasonText(one.missed_because, one.text)}
              </p>
            </li>
          );
        })}
      </ul>
      {isCut && <Button onClick={showAll}>Show all {diary.length} of the last weeks</Button>}
    </div>
  );
}
