import type { ReactNode } from "react";
import { SiteFooter, SiteHeader } from "./Frame";
import { APP, HOME } from "./links";
import { MotionSwitch, PauseButton } from "./motion";
import css from "./Next.module.css";
import { Changes } from "./previews/Changes";
import { Coverage } from "./previews/Coverage";
import { Lesson } from "./previews/Lesson";
import { Orders } from "./previews/Orders";
import { Ranking } from "./previews/Ranking";
import site from "./Site.module.css";
import { cx } from "./cx";

/** Coming next: five planned features, each with a small loop */
export function Next() {
  return (
    <MotionSwitch>
      <div className={site.page}>
        <SiteHeader
          links={[
            { name: "Home", href: HOME },
            { name: "Open the app", href: APP },
          ]}
        />
        <main>
          <div className={cx(site.inner, css.intro)}>
            <div>
              <h1>What it learns to do next</h1>
              <p>Five things in the works. Each preview runs on sample data.</p>
            </div>
            <PauseButton what="the previews" />
          </div>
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
        <SiteFooter>Research project. Not investment advice. Plans can change.</SiteFooter>
      </div>
    </MotionSwitch>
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
    <section className={css.feature}>
      <div className={cx(site.inner, css.sides)}>
        <div>
          <p className={css.when}>{when}</p>
          <h2>{title}</h2>
          <p className={css.text}>{text}</p>
        </div>
        {children}
      </div>
    </section>
  );
}
