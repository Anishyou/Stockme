import css from "./Gate.module.css";

/** The gate of handover/PRODUCT.md. Only the owner changes it, and there first. */
const CONDITIONS = [
  { name: "Enough results", text: "At least 200 scored events, all forecast live." },
  {
    name: "Better than both baselines",
    text: "On whether a stock beats its index after the report: a better Brier score than the base rate and than a single agent, with a 95% interval that excludes zero improvement.",
  },
  {
    name: "Ahead of index funds",
    text: "The paper portfolio, priced in euros at Scalable Capital quotes, is ahead of a matching mix of S&P 500 and DAX funds after fees, spreads and tax.",
  },
  { name: "Your limit and your yes", text: "A fixed loss limit, and every order approved by you." },
];

/** What has to hold before any of this may touch real money */
export function Gate() {
  return (
    <section aria-labelledby="gate" className={css.gate}>
      <div className={css.intro}>
        <h2 id="gate">Before any real money</h2>
        <p>All four must hold. Until then this stays play money.</p>
      </div>
      <ol className={css.conditions}>
        {CONDITIONS.map(({ name, text }) => (
          <li key={name}>
            <h3>{name}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
