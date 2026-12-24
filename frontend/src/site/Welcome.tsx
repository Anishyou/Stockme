import { SiteFooter } from "./Frame";
import { Hero } from "./Hero";
import { MotionSwitch } from "./motion";
import { Moves } from "./Moves";
import { TrackRecord } from "./TrackRecord";
import site from "./Site.module.css";

/** The landing page */
export function Welcome() {
  return (
    <MotionSwitch>
      <div className={site.page}>
        <main>
          <Hero />
          <Moves />
          <TrackRecord />
        </main>
        <SiteFooter>Research project. Not investment advice.</SiteFooter>
      </div>
    </MotionSwitch>
  );
}
