import { useState, type ReactNode } from "react";
import { cx } from "./cx";
import { SiteFooter, SiteHeader } from "./Frame";
import { HOME } from "./links";
import { MotionSwitch, useMotion, useRunning } from "./motion";
import css from "./Next.module.css";
import { Changes } from "./previews/Changes";
import { Coverage } from "./previews/Coverage";
import { Lesson } from "./previews/Lesson";
import { Orders } from "./previews/Orders";
import { Ranking } from "./previews/Ranking";
import Landscape, { canDraw } from "./scene/Landscape";
import { picture } from "./scene/picture";
import { Still } from "./scene/Still";
import { Story } from "./scene/story";
import { both, useRoom } from "./scene/useRoom";
import site from "./Site.module.css";

const LINKS = [{ name: "Home", href: HOME }];

/** Coming next: five planned features, each with a small loop */
export function Next() {
  return (
    <MotionSwitch>
      <Page />
    </MotionSwitch>
  );
}

function Page() {
  const { paused } = useMotion();
  return (
    <div className={cx(site.page, paused && site.paused)}>
      <SiteHeader links={LINKS} />
      <main>
        <Intro />
        <Feature
          when="Waits for the first results"
          title="Which AI forecasts best?"
          text="Every judge can run on its own model, so each result is also a race between models. The scoring is built. There’s no ranking until all of them have judged the same 30 events."
        >
          <Ranking />
        </Feature>
        <Feature
          when="Planned for version 1"
          title="It notices what they stopped saying"
          text="Each new report will be compared with the last one, line by line. Softer promises and new risks will go straight to the bull and the bear."
        >
          <Changes />
        </Feature>
        <Feature
          when="Planned for version 1"
          title="Every wrong call gets an explanation"
          text="After each result, an agent will work out what the team missed. Its idea will only be tested if you say so, and only kept if it helps."
        >
          <Lesson />
        </Feature>
        <Feature
          when="Step by step"
          title="From 20 stocks to every stock on Scalable"
          text="It starts with 10 US and 10 German companies. The plan is to grow to 100, and after version 1 to research any stock you ask for."
        >
          <Coverage />
        </Feature>
        <Feature
          when="Only if the track record earns it"
          title="Orders that wait for your yes"
          text="Today there is no connection to a broker. Only if all four conditions are met may it prepare an order at Scalable Capital. It will never place one alone."
        >
          <Orders />
        </Feature>
      </main>
      <SiteFooter links={LINKS}>
        Research project. Not investment advice. Plans can change.
      </SiteFooter>
    </div>
  );
}

/** The blue panel with the same prices in the distance as on the landing page, but no question */
function Intro() {
  const { still } = useMotion();
  const [works, setWorks] = useState(() => still || canDraw());
  const [room, view] = useRoom(false);
  const [seen, running] = useRunning(0.1);
  const [area] = useState(() => both(room, seen));
  const [story] = useState(() => new Story([]));
  return (
    <section ref={area} className={cx(site.panel, css.intro)}>
      {view &&
        (works && !still ? (
          <Landscape
            view={view}
            story={story}
            running={running}
            onFail={() => {
              setWorks(false);
            }}
          />
        ) : (
          <Still picture={picture(story, view)} view={view} />
        ))}
      <div className={site.words} data-part="words">
        <p className={site.pill}>Coming next</p>
        <h1>What it learns to do next</h1>
        <p>Five things in the works. Each preview runs on sample data.</p>
      </div>
      <div className={css.gap} />
    </section>
  );
}

function Feature({
  when,
  title,
  text,
  children,
}: {
  when: string;
  title: string;
  text: string;
  children: ReactNode;
}) {
  return (
    <section className={cx(site.band, css.feature)}>
      <div>
        <p className={css.when}>{when}</p>
        <h2 className={site.title}>{title}</h2>
        <p className={site.lead}>{text}</p>
      </div>
      {children}
    </section>
  );
}
