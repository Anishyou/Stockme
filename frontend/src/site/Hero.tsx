import { useEffect, useEffectEvent, useState, type ReactNode } from "react";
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
import { useRoom } from "./scene/useRoom";
import { CARD, heightOf, type View } from "./scene/view";
import site from "./Site.module.css";

/** The main headline. The name of the page in welcome.html says the same, and a test compares them. */
export const HEADLINE = "Watch AI argue about earnings";

/** Two analysts of documents, one of numbers, the bull and the bear */
const TEAM = 5;
const JUDGES = 5;
export const ARGUE = 6200;
export const REST = 6500;

type Phase = "arguing" | "locking" | "locked";

const locked = (sample: Scene, judges: number) =>
  `${sample.name} is locked at ${median(answersOf(sample, judges))}%. ${
    judges % 2 ? "The middle answer counts." : "That is halfway between the two middle answers."
  }`;

/** The first screen: what Stockme does, and a picture that does it */
export function Hero() {
  const { still } = useMotion();
  // Nobody needs to try it for a visitor who gets the still picture anyway.
  const [works, setWorks] = useState(() => still || canDraw());
  return works && !still ? (
    <LiveHero
      onFail={() => {
        setWorks(false);
      }}
    />
  ) : (
    <StillHero />
  );
}

function StillHero() {
  const [ref, view] = useRoom(true);
  const sample = SCENES[0];
  return (
    <Layout
      area={ref}
      picture={
        view && (
          <>
            <Still picture={picture(finished(answersOf(sample, JUDGES)), view)} view={view} />
            <Beside view={view} sample={sample} judges={JUDGES} phase="locked" />
          </>
        )
      }
      status={locked(sample, JUDGES)}
    />
  );
}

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

/** The argument, the lock and a rest, over and over with two samples in turn */
function LiveHero({ onFail }: { onFail: () => void }) {
  const { setPaused } = useMotion();
  const [panel, view] = useRoom(true);
  const [seen, running] = useRunning(0.2);
  const [area] = useState(() => (element: HTMLElement | null) => {
    const ends = [panel(element), seen(element)];
    return () => {
      for (const end of ends) if (typeof end === "function") end();
    };
  });
  const [{ phase, turn, judges, news, asked }, setShow] = useState(() => fresh(0));
  const [story] = useState(() => new Story(answersOf(SCENES[0], JUDGES)));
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
      picture={
        view && (
          <div className={cx(!running && css.held)}>
            <Landscape
              view={view}
              story={story}
              running={running}
              onFrame={() => {
                if (phase === "locking" && story.locked) setShow((show) => ({ ...show, phase: "locked" }));
              }}
              onFail={onFail}
            />
            <Beside key={turn} view={view} sample={sample} judges={judges} phase={phase} news={news} />
          </div>
        )
      }
      status={status}
      live={asked}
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
          story.join(answersOf(sample, judges + 1));
          setShow((show) => ({ ...show, judges: show.judges + 1 }));
        })}
      >
        {other}
      </Act>
    </Layout>
  );
}

/** A button that can become useless under the finger. It keeps the focus then, but does nothing. */
function Act({ idle, onClick, children }: { idle: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      className={cx(buttons.clear, buttons.small)}
      aria-disabled={idle}
      onClick={idle ? undefined : onClick}
    >
      {children}
    </button>
  );
}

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
  const { scale, narrow, width } = view;
  if (!scale) return null;
  const at = (x: number, y: number) => ({ "--x": `${Math.round(x)}px`, "--y": `${Math.round(y)}px` });
  const answer = median(answersOf(sample, judges));
  const point = heightOf(view, answer);
  // On phones there is no room beside the scale, so the words stand on it.
  const beside = narrow ? width - 16 - 158 : scale.x + 26;
  const card = narrow
    ? at(width - 16 - 150, point + (answer > 50 ? 94 : -94))
    : at(scale.x + CARD - 184, point);
  return (
    <>
      <span className={css.end} style={vars(at(scale.x, scale.top - 16))}>
        Sure beat
      </span>
      <span className={css.end} style={vars(at(scale.x, scale.bottom + 16))}>
        Sure miss
      </span>
      {sample.talk.map((line, i) => (
        <p
          key={line}
          className={cx(css.say, i % 2 ? css.bear : css.bull, i < 2 && css.first, phase !== "arguing" && css.hushed)}
          style={vars({
            ...at(beside, heightOf(view, i % 2 ? 14 : 86)),
            "--from": `${SAID[i] ?? 0}s`,
            "--until": `${(SAID[i + 2] ?? 0) - 0.15}s`,
          })}
        >
          <strong>{i % 2 ? "Bear" : "Bull"}</strong>
          {line}
        </p>
      ))}
      <div className={cx(css.card, phase === "locked" && css.shown)} style={vars(card)}>
        <span className={css.locked}>
          <Icon name="lock" size={15} />
          Locked
        </span>
        <strong className={css.number}>{answer}%</strong>
        <span className={css.what}>chance of a beat</span>
      </div>
      {news > 0 && (
        <div key={news}>
          <span className={css.shield} style={vars(at(scale.x, point))} />
          <span
            className={css.news}
            style={vars({ ...at(scale.x, point), "--away": narrow ? "60px" : "150px" })}
          >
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
  picture,
  status,
  live,
  children,
}: {
  area: (element: HTMLElement | null) => void;
  picture: ReactNode;
  status: string;
  live?: boolean;
  children?: ReactNode;
}) {
  return (
    <section ref={area} className={cx(site.panel, css.hero)}>
      <div
        role="img"
        aria-label="The price of a share runs to today. From there, orange and violet lines pull towards a sure beat and a sure miss, with the judges between them. At the lock, the judges place their answers on a scale. The outer ones drop out in pairs, and the line runs on to the middle one."
      >
        {picture}
      </div>
      <div className={site.words} data-part="words">
        <p className={site.pill}>Research project</p>
        <h1>{HEADLINE}</h1>
        <p>
          Will this company beat expectations? AI agents argue both sides. Their answer is locked
          before the report. Then we keep score.
        </p>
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
      <div className={css.bar} data-part="bar">
        <div>
          <p className={css.status} aria-live={live ? "polite" : "off"}>
            {status}
          </p>
          <p className={css.sample}>Sample data, no real company.</p>
        </div>
        {children && <div className={css.acts}>{children}</div>}
      </div>
    </section>
  );
}
