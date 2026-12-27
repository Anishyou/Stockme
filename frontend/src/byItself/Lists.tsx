import type { DiaryEntry, Planned, RunStatus, SubjectKind } from "../api/types";
import { showNear } from "../lib/dates";
import { withModelNames } from "../lib/models";
import { useShowAll } from "../lib/useShowAll";
import { capital, sentence } from "../lib/words";
import { runLink } from "../run/address";
import { Button } from "../ui/Button";
import { State, type Tone } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import css from "./ByItself.module.css";
import { missedText, needsOwner, waitingText, wayOut } from "./words";

/** A long list opens in parts. */
const FIRST = 5;

function Name({ of: { company, period, one_model: alone }, href }: { of: Planned | DiaryEntry; href?: string | null }) {
  const name = (
    <>
      <bdi>{company}</bdi>
      {period && `, ${period}`}
    </>
  );
  return (
    <>
      {href ? <a href={href}>{name}</a> : name}
      {alone && (
        <>
          {" "}
          <span className={css.alone}>One model alone</span>
        </>
      )}
    </>
  );
}

function WayOut({ to: { text, href } }: { to: ReturnType<typeof wayOut> }) {
  return (
    <a className={css.way} href={href}>
      {text}
    </a>
  );
}

/** What comes next, and when */
export function Plan({ kind, plan }: { kind: SubjectKind; plan: Planned[] }) {
  const { list, shown, isCut, showAll } = useShowAll(plan, FIRST);
  return (
    <div className={css.part}>
      <h3>What comes next</h3>
      {plan.length === 0 && <p className={css.quiet}>Nothing is planned.</p>}
      <ul ref={list}>
        {shown.map((one) => (
          <li key={`${String(one.company_id)} ${one.opens_at} ${String(one.one_model)}`} className={css.item}>
            <p className={css.name}>
              <Name of={one} />
            </p>
            <p className={css.when}>
              {whenText(one)}
              {byTeam(one)}
            </p>
            {one.in_the_way && (
              <p className={css.why}>
                {needsOwner(one) ? <State tone="warn">Needs you</State> : <State tone="on">Not yet</State>}{" "}
                {waitingText(one.in_the_way.reason, one.in_the_way.text)}{" "}
                <WayOut to={wayOut(kind, one.in_the_way.reason, one)} />
              </p>
            )}
          </li>
        ))}
      </ul>
      {isCut && <Button onClick={showAll}>Show all {plan.length}</Button>}
    </div>
  );
}

/** The team can have changed since, and the number is what tells two of them apart. */
const byTeam = ({ one_model: alone, lineup_id: team }: Planned | DiaryEntry) => (alone ? "" : `, team ${team}`);

const whenText = ({ opens_at: opens, ends_at: ends }: Planned) =>
  new Date(opens) <= new Date() ? `Can start now, until ${showNear(ends)}` : `${showNear(opens)} to ${showNear(ends)}`;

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
      <h3>What happened in the last five weeks</h3>
      {diary.length === 0 && <p className={css.quiet}>Nothing has started by itself yet, and nothing was missed.</p>}
      <ul ref={list}>
        {shown.map((one) => {
          const { run_id: run, subject_id: subject, status } = one;
          const [tone, word] = status ? ENDED[status] : (["warn", "Missed"] as const);
          return (
            <li key={`${String(run)} ${String(one.company_id)} ${one.at}`} className={css.item}>
              <p className={css.name}>
                <Name of={one} href={run !== null && subject !== null ? runLink(kind, subject, run) : null} />
                {one.made_up && run !== null && (
                  <>
                    {" "}
                    <TestMark />
                  </>
                )}
              </p>
              <p className={css.when}>
                {run === null ? "Until" : "Started"} {showNear(one.at)}
                {byTeam(one)}
              </p>
              <p className={css.why}>
                <State tone={tone}>{word}</State>{" "}
                {one.missed_because && (
                  <>
                    {missedText(one.missed_because, one.text)} <WayOut to={wayOut(kind, null, one)} />
                  </>
                )}
                <WithoutForecast kind={kind} entry={one} />
              </p>
            </li>
          );
        })}
      </ul>
      {isCut && <Button onClick={showAll}>Show all {diary.length}</Button>}
    </div>
  );
}

/** Why a run left no forecast, and until when somebody can start another one */
function WithoutForecast({
  kind,
  entry: { status, by_hand: byHand, text, try_until: until, subject_id: subject },
}: {
  kind: SubjectKind;
  entry: DiaryEntry;
}) {
  if (status !== "failed" && status !== "cancelled") return null;
  const cancelled = status === "cancelled";
  const why = cancelled ? "It was cancelled." : capital(sentence(withModelNames(text ?? "No reason was recorded")));
  return (
    <>
      {byHand
        ? `You started this one yourself. It ${cancelled ? "was cancelled" : "failed"}, so there is no forecast.`
        : `${why} It is not tried again by itself.`}
      {until !== null && subject !== null && (
        <>
          {" "}
          You can{" "}
          <a className={css.way} href={runLink(kind, subject)}>
            start it yourself
          </a>{" "}
          until {showNear(until)}.
        </>
      )}
    </>
  );
}
