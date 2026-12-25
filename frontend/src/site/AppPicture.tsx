import css from "./AppPicture.module.css";
import { cx } from "./cx";
import { vars } from "./ErrorBar";
import { Mark } from "./Frame";
import { Icon } from "./Icons";
import site from "./Site.module.css";

/** An invented question about a share price, which is what the app asks first */
const ASK = { company: "Sample Software", days: "In a week", price: "$84.20" };
const ANSWER = 69;

/** Where the room is narrow, every second judge stands one row higher, as in the app. */
const JUDGES = [
  { answer: 50, row: 0 },
  { answer: 60, row: 1 },
  { answer: ANSWER, row: 0 },
  { answer: 77, row: 1 },
  { answer: 86, row: 0 },
];

const SIDES = [
  {
    name: "Bull",
    look: css.bull,
    says: ["Orders grew 9%.", "Closed higher in 9 of 14 weeks."],
  },
  {
    name: "Bear",
    look: css.bear,
    says: ["Much is in the price already.", "The outlook got vaguer."],
  },
];

/** The app names the market, which would look real here. */
const VOICES = [
  { name: "Our agents", chance: ANSWER, look: css.ours },
  { name: "Prediction market", chance: 61, look: undefined },
  { name: "One model alone", chance: 78, look: undefined },
];

/**
 * One question in the app, built from its parts instead of being photographed. For everybody it is
 * one picture: what looks like a button is a plain word that nobody can press or reach.
 */
export function AppPicture() {
  return (
    <section className={cx(site.band, site.grey)}>
      <div className={css.intro}>
        <h2 className={site.title}>Ask in one row, see who says what</h2>
        <p className={site.lead}>
          The agents also forecast whether a company beats its earnings estimate. Our
          team stands on one scale with one model alone, and with a prediction market if it asks the
          same question. The result shows who was closest.
        </p>
      </div>
      <figure className={css.figure}>
        <div
          role="img"
          aria-label={`The app with a sample question about a share price. The bull and the bear argue, five judges answer from 50 to 86 percent, and the middle answer of ${ANSWER} percent is locked. Beside it stands who says what.`}
          className={cx(css.window, site.rise)}
        >
          <Head />
          <div className={css.body}>
            <div className={cx(css.card, css.ask)}>
              <span className={css.kinds}>
                <span className={css.chosen}>
                  Share price<span className={css.asks}>: will it go up?</span>
                </span>
                <span>
                  Earnings<span className={css.asks}>: will they beat?</span>
                </span>
              </span>
              <span className={css.field}>
                {ASK.company}
                <Icon name="down" size={16} />
              </span>
              <span className={css.field}>
                {ASK.days}
                <Icon name="down" size={16} />
              </span>
              <span className={css.start}>Start the run</span>
            </div>

            {SIDES.map(({ name, look, says }) => (
              <div key={name} className={cx(css.card, css.side, look)}>
                <b>{name}</b>
                {says.map((line) => (
                  <p key={line}>{line}</p>
                ))}
              </div>
            ))}

            <div className={css.card}>
              <p className={css.name}>
                <b>5 judges</b> The middle answer counts
              </p>
              <div className={css.lane}>
                {JUDGES.map(({ answer, row }) => (
                  <span
                    key={answer}
                    className={cx(answer === ANSWER && css.middle)}
                    style={vars({ "--at": `${answer}%`, "--row": row })}
                  >
                    {answer}
                  </span>
                ))}
              </div>
              <p className={css.ends}>
                <span>Surely not</span>
                <span>50%</span>
                <span>Surely above</span>
              </p>
            </div>

            <div className={cx(css.card, css.voices)}>
              <b>Who says what</b>
              <ul>
                {VOICES.map(({ name, chance, look }) => (
                  <li key={name} className={look}>
                    <span>{name}</span>
                    <i style={vars({ "--at": `${chance}%` })} />
                    <b>{chance}%</b>
                  </li>
                ))}
              </ul>
            </div>

            <div className={css.answer}>
              <strong>{ANSWER}%</strong>
              <p>
                <b>chance of closing above {ASK.price}.</b> The judges ranged from 50% to 86%.
              </p>
              <span className={css.lock}>
                <Icon name="lock" size={15} />
                Locked
              </span>
            </div>
          </div>
        </div>
        <figcaption>A picture of the app. Sample data, no real company.</figcaption>
      </figure>
    </section>
  );
}

function Head() {
  return (
    <div className={css.head}>
      <b>
        <Mark size={26} />
        Stockme
      </b>
      <span className={css.tabs}>
        <span className={css.tab}>Ask</span>
        <span>Forecasts</span>
        <span>Lab</span>
        <span>
          Invest <em>preview</em>
        </span>
        <span>About</span>
      </span>
      <span className={css.themes}>
        <span className={css.tab}>
          <Icon name="sun" size={19} />
        </span>
        <span>
          <Icon name="moon" size={19} />
        </span>
      </span>
    </div>
  );
}
