import { useState } from "react";
import { useInView } from "../lib/browser";
import button from "../ui/Button.module.css";
import { cx } from "./cx";
import { ErrorBar } from "./ErrorBar";
import { NEXT } from "./links";
import { useMotion } from "./motion";
import css from "./TrackRecord.module.css";
import { CALLS, verdict } from "./samples";
import site from "./Site.module.css";

/** Sample calls, wrong ones beside right ones, and what can be checked about the lock */
export function TrackRecord() {
  const { still } = useMotion();
  const [ref, inView] = useInView(0.12);
  // Once they have come in, the calls stay.
  const [seen, setSeen] = useState(false);
  if (inView && !seen) setSeen(true);
  const shown = seen || still;

  return (
    <section id="record" ref={ref} className={site.band}>
      <div className={site.inner}>
        <div className={site.top}>
          <h2>Wrong calls stand next to right ones</h2>
          <p className={site.note}>Sample data. The first real season is planned for spring 2027.</p>
        </div>
        <ul className={css.calls}>
          {CALLS.map((call) => (
            <li key={call.name}>
              <div>
                <h3>{call.name}</h3>
                <p className={css.said}>
                  We said {call.chance}%. It {call.beat ? "beat" : "missed"}.{" "}
                  <strong>{verdict(call)}</strong>
                </p>
              </div>
              <div
                className={css.track}
                role="img"
                aria-label={`Forecast ${call.chance} percent, result ${call.beat ? "beat" : "miss"}`}
              >
                <ErrorBar call={call} said={shown} known={shown} />
                <p className={css.ends}>
                  <span>Miss</span>
                  <span>Beat</span>
                </p>
              </div>
            </li>
          ))}
        </ul>
        <p className={site.note}>
          The filled dot is what we said. The ring is what happened. The bar between them is our
          error.
        </p>

        <div className={css.proof}>
          <h3>Why trust the lock?</h3>
          <div>
            <p>
              The database takes a forecast only before the report, and then refuses to change or
              delete it. Whoever owns a database could still get around that, so each forecast also
              has a fingerprint that fits only its exact text.
            </p>
            <p>
              <strong>Planned:</strong> publishing the fingerprints before the report, so that
              anyone can check the forecasts afterwards.
            </p>
          </div>
        </div>
        <a className={cx(button.outline, site.action)} href={NEXT}>
          See what’s coming next
        </a>
      </div>
    </section>
  );
}
