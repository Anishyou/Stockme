import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import { count } from "../lib/words";
import buttons from "./Buttons.module.css";
import { cx } from "./cx";
import { vars } from "./ErrorBar";
import css from "./Hero.module.css";
import { Icon } from "./Icons";
import { APP } from "./links";
import { useMotion, useRunning } from "./motion";
import { answersOf, MOST_JUDGES, SCENES, type Scene } from "./samples";
import Landscape, { canDraw } from "./scene/Landscape";
import { median } from "./scene/lock";
import { picture } from "./scene/picture";
import { Still } from "./scene/Still";
import { finished, Story } from "./scene/story";
import { both, useRoom } from "./scene/useRoom";
import { heightOf, type View } from "./scene/view";
import site from "./Site.module.css";
import { WORDS } from "./words";

/** Two analysts of documents, one of numbers, the bull and the bear */
const TEAM = 5;
const JUDGES = 5;
export const ARGUE = 6200;
export const REST = 4500;

type Phase = "arguing" | "locking" | "locked";

const locked = (sample: Scene, judges: number) =>
  `${sample.name} is locked at ${median(answersOf(sample, judges))}%. ${
    judges % 2 ? "The middle answer counts." : "That is halfway between the two middle answers."
  }`;

interface Show {
  phase: Phase;
  /** Which sample is on */
  turn: number;
  judges: number;
  /** Pieces of late news thrown at the locked answer */
  news: number;
  /** The status is read out after a press, not each time the loop comes around. */
  asked: boolean;
}

const fresh = (turn: number): Show => ({
  phase: "arguing",
  turn,
  judges: JUDGES,
  news: 0,
  asked: false,
});

/** How the status is read out: not at all, when it changes, or because it takes the focus */
type Voice = "off" | "polite" | "focus";

/**
 * The first screen: what Stockme does, and a picture that does it. The argument, the lock and a
 * rest come over and over, with two samples in turn. Where nothing can move, the picture shows
 * the locked answer, and nobody is offered a button that would do nothing.
 */
export function Hero() {
  const { still, setPaused } = useMotion();
  const [works] = useState(() => still || canDraw());
  const [failed, setFailed] = useState<"told" | "silent" | null>(null);
  /** The focus is on a button of the picture, which must not drop it when it goes. */
  const [held, setHeld] = useState(false);
  const [panel, view] = useRoom(true);
  const [seen, inSight] = useRunning(0.2);
  const [area] = useState(() => both(panel, seen));
  const [{ phase, turn, judges, news, asked }, setShow] = useState(() => fresh(0));
  const [story] = useState(() => new Story(answersOf(SCENES[0], JUDGES)));
  const stands = still || !works || failed !== null;
  const running = inSight && !stands;
  const sample = SCENES[turn % 2 ? 1 : 0];
  const open = phase === "arguing";

  const lock = () => {
    story.lock();
    setShow((show) => ({ ...show, phase: "locking" }));
  };
  const reopen = (next: number) => {
    story.reopen(answersOf(SCENES[next % 2 ? 1 : 0], JUDGES));
    setShow(fresh(next));
  };
  const goOn = useEffectEvent(() => {
    if (open) lock();
    else reopen(turn + 1);
  });
  useEffect(() => {
    if (!running || phase === "locking") return;
    const timer = setTimeout(goOn, open ? ARGUE : REST);
    return () => {
      clearTimeout(timer);
    };
    // Whoever adds a judge or throws news gets the whole time again.
  }, [running, phase, open, judges, news]);

  /** A press also plays a page that was paused. */
  const press = (act: () => void) => () => {
    setPaused(false);
    act();
    setShow((show) => ({ ...show, asked: true }));
  };

  /** The picture stops, but keeps the company and the judges. Whoever has used it is told once. */
  const fail = () => {
    setFailed((before) => before ?? (asked || held ? "told" : "silent"));
  };

  if (stands) {
    const end = locked(sample, judges);
    return (
      <Layout
        area={area}
        view={view}
        picture={
          view && (
            <>
              <Still picture={picture(finished(answersOf(sample, judges)), view)} view={view} />
              <Beside view={view} sample={sample} judges={judges} phase="locked" />
            </>
          )
        }
        status={failed === "told" ? `Too slow to move here. ${end}` : end}
        voice={held ? "focus" : failed === "told" ? "polite" : "off"}
        onHold={setHeld}
      />
    );
  }

  const status = open
    ? `${count(TEAM + judges, "agent")} are arguing about ${sample.name}.`
    : phase === "locking"
      ? "The judges are answering."
      : news > 0
        ? "Too late. A locked forecast stays as it is."
        : locked(sample, judges);

  const main = phase === "locked" ? "Replay" : "Lock the forecast";
  const other = phase === "locked" ? "Throw in late news" : "Add a judge";
  return (
    <Layout
      area={area}
      view={view}
      picture={
        view && (
          <div className={cx(!running && css.held)}>
            <Landscape
              view={view}
              story={story}
              running={running}
              onFrame={() => {
                if (phase === "locking" && story.locked)
                  setShow((show) => ({ ...show, phase: "locked" }));
              }}
              onFail={fail}
            />
            <Beside
              key={turn}
              view={view}
              sample={sample}
              judges={judges}
              phase={phase}
              news={news}
            />
          </div>
        )
      }
      status={status}
      voice={asked ? "polite" : "off"}
      onHold={setHeld}
    >
      <Act
        idle={phase === "locking"}
        onClick={press(() => {
          if (open) lock();
          else reopen(turn);
        })}
      >
        {main}
      </Act>
      <Act
        idle={phase === "locking" || (open && judges >= MOST_JUDGES)}
        onClick={press(() => {
          if (!open) {
            setShow((show) => ({ ...show, news: show.news + 1 }));
            return;
          }
          // The story counts them, because a second press can come before this is drawn again.
          const more = story.answers.length + 1;
          if (more > MOST_JUDGES) return;
          story.join(answersOf(sample, more));
          setShow((show) => ({ ...show, judges: more }));
        })}
      >
        {other}
      </Act>
    </Layout>
  );
}

/** Milliseconds in which the second click of a double click still belongs to the first one */
const DOUBLE = 500;

/**
 * A button that can become useless under the finger. It keeps the focus then, but does nothing.
 * The second click of a double click does nothing either if the first one has changed the words,
 * because it meant the old ones. A single click and a key always count.
 */
function Act({
  idle,
  onClick,
  children,
}: {
  idle: boolean;
  onClick: () => void;
  children: string;
}) {
  const said = useRef(children);
  const changed = useRef(-Infinity);
  useEffect(() => {
    if (said.current === children) return;
    said.current = children;
    changed.current = performance.now();
  }, [children]);
  return (
    <button
      type="button"
      className={cx(buttons.clear, buttons.small)}
      aria-disabled={idle}
      onClick={({ detail }) => {
        const again = detail > 1 && performance.now() - changed.current < DOUBLE;
        if (!idle && !again) onClick();
      }}
    >
      {children}
    </button>
  );
}

/** How late news flies past the locked answer, in pixels beside it. It never crosses the card. */
const flight = (narrow: boolean) => {
  const [start, hit, back, gone] = narrow ? [60, 8, 24, 42] : [-180, -62, -130, -220];
  return {
    "--start": `${start}px`,
    "--hit": `${hit}px`,
    "--back": `${back}px`,
    "--gone": `${gone}px`,
  };
};

/** Seconds until each of the four arguments is said */
const SAID = [0.4, 1.7, 3.1, 4.4];

/** The words in the picture: the ends of the scale, the arguments, the answer and late news */
function Beside({
  view,
  sample,
  judges,
  phase,
  news = 0,
}: {
  view: View;
  sample: Scene;
  judges: number;
  phase: Phase;
  news?: number;
}) {
  const { scale, narrow, bar, rim, tip } = view;
  if (!scale) return null;
  const at = (x: number, y: number) => ({
    "--x": `${Math.round(x)}px`,
    "--y": `${Math.round(y)}px`,
  });
  const answer = median(answersOf(sample, judges));
  const point = heightOf(view, answer);
  const right = scale.x + 26;
  // On phones the words stand left of the scale, where no line runs at that moment: over the way to
  // today, under the way to a no, and with the answer on the side that its line leaves free.
  const bull = narrow ? at(rim, scale.top - 8) : at(right, heightOf(view, 86));
  const bear = narrow
    ? at(Math.min(tip.x - 34, scale.x - 46 - 140), bar - 8)
    : at(right, heightOf(view, 14));
  const falls = answer < 50;
  const card = narrow ? at(scale.x - 46, falls ? scale.top - 5 : bar - 8) : at(right, point);
  return (
    <>
      <span
        className={cx(css.end, css.title)}
        style={vars(at(scale.x, scale.top - (narrow ? 18 : 44)))}
      >
        {WORDS.scale}
      </span>
      <span className={css.end} style={vars(at(scale.x, scale.top - 18))}>
        {WORDS.yes}
      </span>
      <span className={css.end} style={vars(at(scale.x, scale.bottom + 17))}>
        {WORDS.no}
      </span>
      {sample.talk.map((line, i) => (
        <p
          key={line}
          className={cx(
            css.say,
            i % 2 ? css.bear : css.bull,
            i < 2 && css.first,
            phase !== "arguing" && css.hushed,
          )}
          style={vars({
            ...(i % 2 ? bear : bull),
            "--from": `${SAID[i] ?? 0}s`,
            "--until": `${(SAID[i + 2] ?? 0) - 0.15}s`,
          })}
        >
          <strong>{i % 2 ? "Bear" : "Bull"}</strong>
          {line}
        </p>
      ))}
      <div
        className={cx(css.card, falls && css.falls, phase === "locked" && css.shown)}
        style={vars(card)}
      >
        <span className={css.locked}>
          <Icon name="lock" size={15} />
          Locked
        </span>
        <strong className={css.number}>{answer}%</strong>
        <span className={css.what}>{WORDS.card}</span>
      </div>
      {news > 0 && (
        <div key={news}>
          <span className={css.shield} style={vars(at(scale.x, point))} />
          <span className={css.news} style={vars({ ...at(scale.x, point), ...flight(narrow) })}>
            Late news
          </span>
        </div>
      )}
    </>
  );
}

/** The text is there from the start. The picture comes behind it and moves nothing. */
function Layout({
  area,
  view,
  picture,
  status,
  voice,
  onHold,
  children,
}: {
  area: (element: HTMLElement | null) => void;
  view: View | null;
  picture: ReactNode;
  status: string;
  voice: Voice;
  /** Whether the focus is in the bar with the buttons */
  onHold: (held: boolean) => void;
  children?: ReactNode;
}) {
  const told = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (voice === "focus") told.current?.focus();
  }, [voice]);
  return (
    <section ref={area} className={cx(site.panel, css.hero, view?.narrow && css.narrow)}>
      <div
        role="img"
        aria-label={`The price of a share runs to today. From there, an orange line pulls towards "${WORDS.yes}" and a violet one towards "${WORDS.no}", with the judges between them. At the lock, the judges place their answers on this scale. The outer ones drop out in pairs, and a line of dashes runs to the middle one.`}
      >
        {picture}
      </div>
      <div className={site.words} data-part="words">
        <p className={site.pill}>Research project</p>
        <h1>{WORDS.headline}</h1>
        <p>{WORDS.lead}</p>
        <div className={site.buttons}>
          <a className={buttons.white} href={APP}>
            Open the app
          </a>
          <a className={buttons.clear} href="#how">
            See how it works
          </a>
        </div>
      </div>
      <div className={css.gap} />
      <div
        className={css.bar}
        data-part="bar"
        onFocus={() => {
          onHold(true);
        }}
        onBlur={() => {
          onHold(false);
        }}
      >
        <div className={css.told}>
          <p
            ref={told}
            className={css.status}
            // With the focus on it, it is read out anyway.
            aria-live={voice === "polite" ? "polite" : "off"}
            tabIndex={voice === "focus" ? -1 : undefined}
          >
            {status}
          </p>
          <p className={css.sample}>Sample data, no real company.</p>
        </div>
        {children && <div className={css.acts}>{children}</div>}
      </div>
    </section>
  );
}
