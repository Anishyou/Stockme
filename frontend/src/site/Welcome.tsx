import { AppPicture } from "./AppPicture";
import { cx } from "./cx";
import { SiteFooter, SiteHeader } from "./Frame";
import { Hero } from "./Hero";
import { MotionSwitch, useMotion } from "./motion";
import { Moves } from "./Moves";
import { TrackRecord } from "./TrackRecord";
import site from "./Site.module.css";

/** The landing page */
export function Welcome() {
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
      <SiteHeader page="welcome" />
      <main>
        <Hero />
        <Moves />
        <AppPicture />
        <TrackRecord />
      </main>
      <SiteFooter page="welcome">Research project. Not investment advice.</SiteFooter>
    </div>
  );
}
