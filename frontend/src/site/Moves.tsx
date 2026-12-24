import type { ReactNode } from "react";
import { cx } from "./cx";
import { ErrorBar, vars } from "./ErrorBar";
import { PauseButton, useBeats } from "./motion";
import css from "./Moves.module.css";
import { MOVES, type Move } from "./samples";
import site from "./Site.module.css";

const BEATS = 18;
/** The beats at which each of the four moves has its turn */
const TURNS = [
  [0, 2],
  [3, 6],
  [7, 10],
  [11, 16],
] as const;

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

  return (
    <section id="how" ref={ref} className={cx(site.band, site.raised)}>
      <div className={site.inner}>
        <div className={site.top}>
          <div>
            <h2>Four moves, locked before the result</h2>
            <p className={css.now}>Now playing: {run.name}. Sample data.</p>
          </div>
          <PauseButton what="the loops" />
        </div>

        <ol className={css.moves}>
          <Step
            turn={0}
            t={t}
            title="Read"
            text="Analysts read company reports and news, and check them against the estimate."
          >
            <div className={css.lines}>
              {LINES.map(([width, from], i) => (
                <span
                  key={i}
                  className={cx(from !== null && css.claim, from !== null && on(from))}
                  style={{ width: `${width}%` }}
                />
              ))}
            </div>
            <p className={cx(css.found, on(2))}>15 claims, each with its source</p>
          </Step>

          <Step
            turn={1}
            t={t}
            title="Argue"
            text="Bull in orange, bear in blue. Each builds its strongest case."
          >
            <div className={css.talk}>
              {run.talk.map((line, i) => (
                <span key={i} className={cx(i % 2 ? css.bear : css.bull, on(3 + i))}>
                  {line}
                </span>
              ))}
            </div>
          </Step>

          <Step
            turn={2}
            t={t}
            title="Lock"
            text="Five judges answer alone. The middle answer is locked, and the database refuses to change it."
          >
            <Judges run={run} t={t} />
            <div className={cx(css.ball, on(10))}>
              <strong>{answer}%</strong>
              Locked
            </div>
          </Step>

          <Step
            turn={3}
            t={t}
            title="Score"
            text="The real number comes out. Wrong calls stay in the record."
          >
            <Score run={run} t={t} />
          </Step>
        </ol>
      </div>
    </section>
  );
}

function Step({
  turn,
  t,
  title,
  text,
  children,
}: {
  turn: 0 | 1 | 2 | 3;
  t: number;
  title: string;
  text: string;
  children: ReactNode;
}) {
  const [from, to] = TURNS[turn];
  const until = turn === 3 ? 14 : to;
  const share = t === BEATS - 1 ? 0 : Math.max(0, Math.min(1, (t - from + 1) / (until - from + 1)));
  return (
    <li>
      <div
        aria-hidden="true"
        className={cx(css.picture, t >= from && t <= to && css.current)}
      >
        {children}
      </div>
      <div aria-hidden="true" className={css.time}>
        <span style={vars({ "--share": share })} />
      </div>
      <h3>{title}</h3>
      <p className={css.text}>{text}</p>
    </li>
  );
}

/** The lock scene in small: the outer answers drop out in pairs. */
function Judges({ run, t }: { run: Move; t: number }) {
  return (
    <div className={cx(css.judges, t >= 7 && t < 10 && css.on)}>
      {run.judges.map((answer, i) => {
        const out = i === 0 || i === 4 ? t >= 8 : t >= 9 && i !== 2;
        const look = t < 7 ? css.above : out ? css.out : i === 2 && t >= 9 ? css.middle : "";
        return (
          <span
            key={i}
            className={look}
            style={vars({ "--at": `${12 + i * 19}%`, "--wait": t === 7 ? `${i * 90}ms` : "0ms" })}
          >
            {answer}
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
      <dl className={cx(css.report, on(11))}>
        <div>
          <dt>Estimate</dt>
          <dd>{run.estimate}</dd>
        </div>
        <div>
          <dt>Reported</dt>
          <dd>{run.reported}</dd>
        </div>
      </dl>
      <div className={css.score}>
        <ErrorBar call={call} said={there(t, 11)} known={there(t, 12)} />
      </div>
      <p className={cx(css.verdict, on(13))}>{run.verdict}</p>
    </>
  );
}
