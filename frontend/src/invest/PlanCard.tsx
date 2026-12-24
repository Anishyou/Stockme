import { list } from "../lib/words";
import card from "./InvestPage.module.css";
import { euro, mayLose, median, planFor, type Setup } from "./money";
import css from "./PlanCard.module.css";
import type { Forecast } from "./samples";
import { SampleTag } from "./SampleTag";

const COUNT = ["No", "One", "Two", "Three", "Four", "Five", "Six"];

/** What the agents would do with the money, and the forecast behind each part of it */
export function PlanCard({ setup }: { setup: Setup }) {
  const { picks, cash, cashPercent } = planFor(setup);
  const most = Math.max(cashPercent, ...picks.map(({ percent }) => percent));
  return (
    <section aria-labelledby="plan" className={card.card}>
      <div>
        <div className={card.head}>
          <h2 id="plan" aria-live="polite">
            The plan: {COUNT[picks.length]?.toLowerCase()} companies, {euro(cash)} in cash
          </h2>
          <SampleTag />
        </div>
        <p className={card.about}>
          {euro(setup.amount)}, {setup.style === "short" ? "short term" : "long term"}, with a loss limit of{" "}
          {euro(mayLose(setup))}. Each purchase would wait for your yes.
        </p>
      </div>
      <ul className={css.rows}>
        {picks.map(({ name, why, forecast, percent, paid }) => (
          <li key={name}>
            <div className={css.what}>
              <h3>{name}</h3>
              <p>{why}</p>
            </div>
            <Part percent={percent} most={most} amount={paid} />
            <Behind name={name} forecast={forecast} />
          </li>
        ))}
        <li className={css.cash}>
          <div className={css.what}>
            <h3>Stays in cash</h3>
            <p>The less you want to lose, the more stays here.</p>
          </div>
          <Part percent={cashPercent} most={most} amount={cash} />
        </li>
      </ul>
      <p className={card.about}>
        How the agents would split the money is not decided yet. These parts are made up.
      </p>
    </section>
  );
}

function Part({ percent, most, amount }: { percent: number; most: number; amount: number }) {
  return (
    <div className={css.part}>
      <span aria-hidden="true" className={css.bar}>
        <span style={{ width: `${(percent / most) * 100}%` }} />
      </span>
      <span className={css.percent}>{percent}%</span>
      <strong>{euro(amount)}</strong>
    </div>
  );
}

/** The sample forecast that speaks for a company, one press away */
function Behind({ name, forecast }: { name: string; forecast: Forecast }) {
  const { claim, judges, bull, bear } = forecast;
  return (
    <details className={css.behind}>
      <summary>
        <strong>{median(judges)}%</strong> {claim}
        <span className="unseen">, sample forecast for {name}</span>
      </summary>
      <div className={css.forecast}>
        <p>
          Sample forecast. The five judges said {list(judges.map((judge) => `${judge}%`))}. The middle
          answer counts.
        </p>
        <dl>
          <div>
            <dt className={css.bull}>Bull</dt>
            <dd>{bull}</dd>
          </div>
          <div>
            <dt className={css.bear}>Bear</dt>
            <dd>{bear}</dd>
          </div>
        </dl>
      </div>
    </details>
  );
}
