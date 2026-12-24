import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import button from "../ui/Button.module.css";
import { cx } from "./cx";
import { SiteHeader } from "./Frame";
import css from "./Hero.module.css";
import { APP, NEXT } from "./links";
import { PauseButton, useMotion, useRunning } from "./motion";
import { answersOf, SCENES, type Scene } from "./samples";
import { median } from "./scene/lock";
import type { Phase } from "./scene/LockScene";
import { MOST_JUDGES, TEAM } from "./scene/stage";
import { StillScene } from "./scene/StillScene";
import site from "./Site.module.css";

const LockScene = lazy(() => import("./scene/LockScene"));

const JUDGES = 5;
const ARGUE = 4200;
const REST = 6500;

const locked = (sample: Scene, judges: number) =>
  `${sample.name} is locked at ${median(answersOf(sample, judges))}%. ${
    judges % 2 ? "The middle answer counts." : "That is halfway between the two middle answers."
  }`;

/** Whether 3D runs here on a graphics card. Without one it would be drawn far too slowly. */
function canDraw(): boolean {
  try {
    const gl = document
      .createElement("canvas")
      .getContext("webgl2", { failIfMajorPerformanceCaveat: true });
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return Boolean(gl);
  } catch {
    return false;
  }
}

export function Hero() {
  const { still } = useMotion();
  // Nobody needs to try it for a visitor who gets the still picture anyway.
  const [works, setWorks] = useState(() => still || canDraw());
  const fail = () => {
    setWorks(false);
  };
  return works && !still ? (
    <Catch onFail={fail}>
      <LiveHero onFail={fail} />
    </Catch>
  ) : (
    <Layout
      picture={<StillScene sample={SCENES[0]} />}
      status={locked(SCENES[0], JUDGES)}
    />
  );
}

interface Show {
  phase: Phase;
  /** Which sample is on */
  turn: number;
  judges: number;
  /** Pieces of late news thrown at the locked ball */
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
  const [ref, running] = useRunning(0.2);
  const [ready, setReady] = useState(false);
  const [{ phase, turn, judges, news, asked }, setShow] = useState(() => fresh(0));
  const sample = SCENES[turn % 2 ? 1 : 0];
  const open = phase === "arguing";

  useEffect(() => {
    if (!running || !ready || phase === "locking") return;
    const timer = setTimeout(
      () => {
        setShow((show) => (open ? { ...show, phase: "locking" } : fresh(show.turn + 1)));
      },
      open ? ARGUE : REST,
    );
    return () => {
      clearTimeout(timer);
    };
  }, [running, ready, phase, open, judges, news]);

  const press = (change: (show: Show) => Partial<Show>) => () => {
    setPaused(false);
    setShow((show) => ({ ...show, ...change(show), asked: true }));
  };

  const status = open
    ? `${count(TEAM.length + judges, "agent")} are arguing about ${sample.name}.`
    : phase === "locking"
      ? "The judges are answering."
      : news > 0
        ? "Too late. A locked forecast stays as it is."
        : locked(sample, judges);

  return (
    <Layout
      area={ref}
      picture={
        <Suspense>
          <LockScene
            answers={answersOf(sample, judges)}
            phase={phase}
            news={news}
            running={running}
            onReady={() => {
              setReady(true);
            }}
            onLocked={() => {
              setShow((show) => ({ ...show, phase: "locked" }));
            }}
            onFail={onFail}
          />
        </Suspense>
      }
      status={status}
      live={asked}
      pause={<PauseButton what="the scene" look="quiet" />}
    >
      <Button
        className={css.wide}
        idle={!ready || phase === "locking"}
        onClick={press(() => (open ? { phase: "locking" } : fresh(turn)))}
      >
        {phase === "locked" ? "Replay" : "Lock the forecast"}
      </Button>
      <Button
        look="quiet"
        className={css.late}
        idle={!ready || phase === "locking" || (open && judges >= MOST_JUDGES)}
        onClick={press((show) => (open ? { judges: show.judges + 1 } : { news: show.news + 1 }))}
      >
        {phase === "locked" ? "Throw in late news" : "Add a judge"}
      </Button>
    </Layout>
  );
}

/** The text is there from the start. The picture comes behind it and moves nothing. */
function Layout({
  area,
  picture,
  status,
  live,
  pause,
  children,
}: {
  area?: (element: HTMLElement | null) => void;
  picture: ReactNode;
  status: string;
  live?: boolean;
  pause?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section ref={area} className={css.hero}>
      <div
        className={css.picture}
        role="img"
        aria-label="Ten agents circle a glass ball in which orange and blue push against each other. At the lock, the judges place their answers on a scale. The outer ones drop out in pairs, and the ball closes around the middle one."
      >
        {picture}
      </div>
      <SiteHeader
        links={[
          { name: "How it works", href: "#how" },
          { name: "Track record", href: "#record" },
          { name: "Coming next", href: NEXT },
        ]}
      />
      <div className={css.text}>
        <h1>Watch AI argue about earnings</h1>
        <p className={css.lead}>
          Will this company beat expectations? AI agents argue both sides. Their answer is locked
          before the report. Then we keep score.
        </p>
        <div className={css.buttons}>
          <a className={cx(button.main, site.action)} href={APP}>
            Open the app
          </a>
          {children}
        </div>
        <p className={css.status} aria-live={live ? "polite" : "off"}>
          {status}
        </p>
        <div className={css.sample}>
          <p>Sample data, no real company.</p>
          {pause}
        </div>
      </div>
    </section>
  );
}

/** If the code of the scene does not arrive or breaks, the still picture takes its place. */
class Catch extends Component<{ onFail: () => void; children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override componentDidCatch() {
    this.props.onFail();
  }

  override render() {
    return this.state.broken ? null : this.props.children;
  }
}
