import { useState } from "react";
import { useInView } from "../lib/browser";
import buttons from "./Buttons.module.css";
import { cx } from "./cx";
import { ErrorBar } from "./ErrorBar";
import { NEXT } from "./links";
import { useMotion } from "./motion";
import css from "./TrackRecord.module.css";
import { CALLS, KINDS, verdict } from "./samples";
import site from "./Site.module.css";

const LOOKS = {
  "Right call.": css.right,
  "Barely right.": css.barely,
  "Wrong call.": css.wrong,
};

/** Sample calls, wrong ones beside right ones, and what can be checked about the lock */
export function TrackRecord() {
  const { still } = useMotion();
  const [ref, inView] = useInView(0.12);
  // Once they have come in, the calls stay.
  const [seen, setSeen] = useState(false);
  if (inView && !seen) setSeen(true);
  const shown = seen || still;

  return (
    <>
      <section id="record" ref={ref} className={site.band}>
        <h2 className={site.title}>Wrong calls stand next to right ones</h2>
        <p className={site.lead}>
          Sample data. The first real earnings season is planned for spring 2027.
        </p>
        <ul className={css.calls}>
          {CALLS.map((call) => {
            const said = verdict(call);
            const kind = KINDS[call.kind];
            const result = call.yes ? kind.yes : kind.no;
            return (
              <li key={call.name} className={site.rise}>
                <div className={css.head}>
                  <h3>{call.name}</h3>
                  <strong className={cx(css.verdict, LOOKS[said])}>{said}</strong>
                </div>
                <p className={css.asks}>{kind.asks}</p>
                <p className={css.said}>
                  We said {call.chance}%. {result.said}
                </p>
                <div
                  className={css.track}
                  role="img"
                  aria-label={`Forecast ${call.chance} percent, result ${result.end.toLowerCase()}`}
                >
                  <ErrorBar call={call} said={shown} known={shown} />
                  <p className={css.ends}>
                    <span>{kind.no.end}</span>
                    <span>{kind.yes.end}</span>
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
        <p className={css.note}>
          The filled dot is what we said. The ring is what happened. The bar between them is our
          error.
        </p>
      </section>

      <section className={cx(site.band, site.grey, css.proof)}>
        <h2 className={site.title}>Why trust the lock?</h2>
        <div>
          <p>
            The database takes a forecast only before its deadline, and then refuses to change or
            delete it. Whoever owns a database could still get around that, so each forecast also
            has a fingerprint that fits only its exact text.
          </p>
          <p>
            <strong>Planned:</strong> publishing the fingerprints before the result, so that anyone
            can check the forecasts afterwards.
          </p>
          <a className={buttons.main} href={NEXT}>
            See what’s coming next
          </a>
        </div>
      </section>
    </>
  );
}
