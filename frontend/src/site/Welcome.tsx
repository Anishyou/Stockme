import { AppPicture } from "./AppPicture";
import { cx } from "./cx";
import { SiteFooter, SiteHeader } from "./Frame";
import { Hero } from "./Hero";
import { NEXT } from "./links";
import { MotionSwitch, useMotion } from "./motion";
import { Moves } from "./Moves";
import { TrackRecord } from "./TrackRecord";
import site from "./Site.module.css";

const LINKS = [
  { name: "How it works", href: "#how" },
  { name: "Track record", href: "#record" },
  { name: "Coming next", href: NEXT },
];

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
      <SiteHeader links={LINKS} />
      <main>
        <Hero />
        <Moves />
        <AppPicture />
        <TrackRecord />
      </main>
      <SiteFooter links={LINKS}>Research project. Not investment advice.</SiteFooter>
    </div>
  );
}
