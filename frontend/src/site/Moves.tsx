import type { ReactNode } from "react";
import { cx } from "./cx";
import { ErrorBar, vars } from "./ErrorBar";
import { useMedia } from "../lib/browser";
import { useBeats, useMotion } from "./motion";
import { Icon } from "./Icons";
import css from "./Moves.module.css";
import { MOVES, type Move } from "./samples";
import site from "./Site.module.css";

const BEATS = 18;
/** The beat at which all of it is there */
const FINISHED = 15;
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

/** One sample run in four pictures, again and again */
export function Moves() {
  const { still } = useMotion();
  // Below each other nobody sees more than one of them, so there they simply stand finished.
  const below = useMedia("(max-width: 960px)");
  const finished = still || below;
  const [ref, beat] = useBeats(850, FINISHED, 0.08, finished);
  const t = beat % BEATS;
  const round = Math.floor(beat / BEATS);
  const run = MOVES[round % 2 ? 1 : 0];
  const on = (from: number) => t >= from && css.on;
  const answer = run.judges[2];
  const turn = TURNS.findLastIndex((from) => t >= from);

  return (
    <section id="how" ref={ref} className={site.band}>
      <h2 className={site.title}>Four moves, locked before the result</h2>
      <p className={site.lead}>
        {finished ? "Example" : "Now playing"}: {run.name}. Sample data.
      </p>

      <ol
        className={cx(css.moves, t === BEATS - 1 && css.leaves, finished && css.finished)}
        style={vars({ "--done": turn / (TURNS.length - 1) })}
      >
        <Step
          number={1}
          turn={turn}
          round={round}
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
          round={round}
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
          round={round}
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
          round={round}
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
  round,
  title,
  text,
  children,
}: {
  number: number;
  /** The step that has its turn, counted from 0 */
  turn: number;
  /** Each round begins with new cards, so that nothing runs backwards. */
  round: number;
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
        <div key={round} className={css.inside}>
          {children}
        </div>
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
            style={vars({ "--at": `${10 + i * 20}%`, "--wait": t === 7 ? `${i * 90}ms` : "0ms" })}
          >
            {t < 7 ? "?" : answer}
          </span>
        );
      })}
    </div>
  );
}

function Score({ run, t }: { run: Move; t: number }) {
  const on = (from: number) => t >= from && css.on;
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
          <dd>{t >= 11 ? run.reported : "?"}</dd>
        </div>
      </dl>
      <div className={css.score}>
        <ErrorBar call={call} said={t >= 11} known={t >= 12} />
      </div>
      <p className={cx(css.verdict, run.verdict.includes("Right") ? css.right : css.wrong, on(13))}>
        {run.verdict}
      </p>
    </>
  );
}
