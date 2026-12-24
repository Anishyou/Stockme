import css from "./AppPicture.module.css";
import { cx } from "./cx";
import { vars } from "./ErrorBar";
import { Icon } from "./Icons";
import { MOVES } from "./samples";
import site from "./Site.module.css";

const RUN = MOVES[0];
const ANSWER = RUN.judges[2];

/** Who has said what about the sample question. The app names the market, which would look real here. */
const VOICES = [
  { name: "Our agents", chance: ANSWER, look: css.ours },
  { name: "Prediction market", chance: 61, look: css.market },
  { name: "One model alone", chance: 78, look: css.alone },
];

/** One question in the app, built from its parts instead of being photographed */
export function AppPicture() {
  return (
    <section className={cx(site.band, site.grey)}>
      <div className={css.intro}>
        <h2 className={site.title}>Ask in one row, see who says what</h2>
        <p className={site.lead}>
          Our agents, a prediction market and one model alone stand on one scale. After the report,
          the page says who was closest.
        </p>
      </div>
      <figure className={css.figure}>
        <div
          role="img"
          aria-label={`The app with a sample question: five judges answer from ${RUN.judges[0]} to ${RUN.judges[4]} percent, and ${ANSWER} percent is locked. Below, the bull and the bear, and beside them who says what.`}
          className={cx(css.window, site.rise)}
        >
          <div className={css.head}>
            <b>Stockme</b>
            <span className={css.tab}>Ask</span>
            <span>Forecasts</span>
            <span>Lab</span>
          </div>
          <div className={css.body}>
            <div className={cx(css.card, css.ask)}>
              <span className={css.kinds}>
                <span className={css.chosen}>Earnings</span>
                <span>Share price</span>
              </span>
              <span className={css.field}>{RUN.name}</span>
              <span className={css.start}>Start</span>
            </div>

            <div className={css.card}>
              <p className={css.small}>Judges</p>
              <p className={css.question}>Will it beat the estimate of {RUN.estimate}?</p>
              <div className={css.answer}>
                <strong>{ANSWER}%</strong>
                <span className={css.lock}>
                  <Icon name="lock" size={14} />
                  Locked
                </span>
              </div>
              <div className={css.track}>
                {RUN.judges.map((judge) => (
                  <span
                    key={judge}
                    className={cx(judge === ANSWER && css.middle)}
                    style={vars({ "--at": `${judge}%` })}
                  />
                ))}
              </div>
              <p className={css.ends}>
                <span>Sure miss</span>
                <span>Sure beat</span>
              </p>
            </div>

            <div className={css.card}>
              <p className={css.small}>Who says what</p>
              <ul className={css.voices}>
                {VOICES.map(({ name, chance, look }) => (
                  <li key={name}>
                    <span>{name}</span>
                    <b>{chance}%</b>
                    <i className={look} style={vars({ "--at": `${chance}%` })} />
                  </li>
                ))}
              </ul>
            </div>

            {(["Bull", "Bear"] as const).map((side, i) => (
              <div key={side} className={cx(css.card, i ? css.bear : css.bull)}>
                <p className={css.side}>{side}</p>
                <p>{RUN.talk[i]}</p>
                <p>{RUN.talk[i + 2]}</p>
              </div>
            ))}
          </div>
        </div>
        <figcaption>A picture of the app. Sample data, no real company.</figcaption>
      </figure>
    </section>
  );
}
