import type { ReactNode } from "react";
import { cx } from "./cx";
import { ErrorBar, vars } from "./ErrorBar";
import { useBeats } from "./motion";
import { Icon } from "./Icons";
import css from "./Moves.module.css";
import { MOVES, type Move } from "./samples";
import site from "./Site.module.css";

const BEATS = 18;
/** The beats at which the turn of each of the four moves begins */
const TURNS = [0, 3, 7, 11];

/** Bars of text, the second number is the beat at which one turns out to be a claim. */
const LINES = [
  [82, null],
  [94, 0],
  [70, null],
  [58, 1],
  [88, null],
  [76, 1],
] as const;

/** Whether what comes at one beat is there. On the last beat all of it leaves. */
const there = (t: number, from: number) => t >= from && t < BEATS - 1;

/** One sample run in four pictures, again and again */
export function Moves() {
  const [ref, beat] = useBeats(850, 15, 0.08);
  const t = beat % BEATS;
  const run = MOVES[Math.floor(beat / BEATS) % 2 ? 1 : 0];
  const on = (from: number) => there(t, from) && css.on;
  const answer = run.judges[2];
  const turn = TURNS.findLastIndex((from) => t >= from);

  return (
    <section id="how" ref={ref} className={site.band}>
      <h2 className={site.title}>Four moves, locked before the result</h2>
      <p className={site.lead}>Now playing: {run.name}. Sample data.</p>

      <ol className={css.moves} style={vars({ "--done": turn / (TURNS.length - 1) })}>
        <Step
          number={1}
          turn={turn}
          title="Read"
          text="Analysts read company reports and news, and check them against the estimate."
        >
          <div className={css.sheet}>
            {LINES.map(([width, from], i) => (
              <span
                key={i}
                className={cx(from !== null && css.claim, from !== null && on(from))}
                style={{ width: `${width}%` }}
              />
            ))}
          </div>
          <p className={cx(css.found, on(2))}>
            <Icon name="check" size={16} />
            15 claims, each with its source
          </p>
        </Step>

        <Step
          number={2}
          turn={turn}
          title="Argue"
          text="Bull in orange, bear in violet. Each builds its strongest case."
        >
          <div className={css.talk}>
            {run.talk.map((line, i) => (
              <span key={i} className={cx(i % 2 ? css.bear : css.bull, on(3 + i))}>
                {i < 2 && <strong>{i % 2 ? "Bear" : "Bull"}</strong>}
                {line}
              </span>
            ))}
          </div>
        </Step>

        <Step
          number={3}
          turn={turn}
          title="Lock"
          text="Five judges answer alone. The middle answer is locked, and the database refuses to change it."
        >
          <Judges run={run} t={t} />
          <p className={cx(css.locked, on(10))}>
            <Icon name="lock" size={17} />
            <strong>{answer}%</strong>
            Locked
          </p>
        </Step>

        <Step
          number={4}
          turn={turn}
          title="Score"
          text="The real number comes out. Wrong calls stay in the record."
        >
          <Score run={run} t={t} />
        </Step>
      </ol>
    </section>
  );
}

function Step({
  number,
  turn,
  title,
  text,
  children,
}: {
  number: number;
  /** The step that has its turn, counted from 0 */
  turn: number;
  title: string;
  text: string;
  children: ReactNode;
}) {
  const place = number - 1;
  return (
    <li className={cx(place === turn && css.current, place > turn && css.waits)}>
      <span aria-hidden="true" className={css.number}>
        {number}
      </span>
      <h3>{title}</h3>
      <p className={css.text}>{text}</p>
      <div aria-hidden="true" className={css.picture}>
        {children}
      </div>
    </li>
  );
}

/** The lock in small: the outer answers drop out in pairs. */
function Judges({ run, t }: { run: Move; t: number }) {
  return (
    <div className={css.judges}>
      {run.judges.map((answer, i) => {
        const out = i === 0 || i === 4 ? t >= 8 : t >= 9 && i !== 2;
        const look = t < 7 ? css.asked : out ? css.out : i === 2 && t >= 9 ? css.middle : "";
        return (
          <span
            key={i}
            className={look}
            style={vars({ "--at": `${12 + i * 19}%`, "--wait": t === 7 ? `${i * 90}ms` : "0ms" })}
          >
            {t < 7 ? "?" : answer}
          </span>
        );
      })}
    </div>
  );
}

function Score({ run, t }: { run: Move; t: number }) {
  const on = (from: number) => there(t, from) && css.on;
  const call = { name: run.name, chance: run.judges[2], beat: run.beat };
  return (
    <>
      <dl className={css.report}>
        <div>
          <dt>Estimate</dt>
          <dd>{run.estimate}</dd>
        </div>
        <div>
          <dt>Reported</dt>
          <dd>{there(t, 11) ? run.reported : "?"}</dd>
        </div>
      </dl>
      <div className={css.score}>
        <ErrorBar call={call} said={there(t, 11)} known={there(t, 12)} />
      </div>
      <p className={cx(css.verdict, run.verdict.includes("Right") ? css.right : css.wrong, on(13))}>
        {run.verdict}
      </p>
    </>
  );
}
