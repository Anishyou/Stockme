import card from "./InvestPage.module.css";
import css from "./HowItWent.module.css";
import {
  change,
  changeOf,
  euro,
  historyOf,
  holdingsOf,
  mayLose,
  worstStretch,
  type Answer,
  type Answers,
  type Setup,
} from "./money";
import { Orders } from "./Orders";
import { Positions } from "./Positions";
import { SAMPLES } from "./samples";
import { SampleTag } from "./SampleTag";
import { ValueChart } from "./ValueChart";

/** What the sample came to: the value over time, the orders that wait, and the positions */
export function HowItWent({
  setup,
  answers,
  onAnswer,
}: {
  setup: Setup;
  answers: Answers;
  onAnswer: (id: string, answer: Answer | undefined) => void;
}) {
  const { amount, style } = setup;
  const { later, unit } = SAMPLES[style];
  const { agents, index } = historyOf(setup);
  const gain = (agents.at(-1) ?? amount) - amount;
  const lead = gain - ((index.at(-1) ?? amount) - amount);
  const worst = worstStretch(agents);
  const worstIndex = worstStretch(index);
  const lowest = Math.min(...agents);
  const room = lowest - (amount - mayLose(setup));

  return (
    <div className={css.parts}>
      <section aria-labelledby="went" className={`${card.card ?? ""} ${css.went ?? ""}`}>
        <div>
          <div className={card.head}>
            <h2 id="went">
              {later}: {result(gain)}, {race(lead)}
            </h2>
            <SampleTag />
          </div>
          <p className={card.about}>
            As if you had said yes to every purchase and sale so far. Invented prices, no fees or
            tax. Reality could go far worse.
          </p>
        </div>
        <ValueChart setup={setup} agents={agents} index={index} worst={worst} />
        <dl className={css.facts}>
          <div>
            <dt className="over">Worst stretch</dt>
            <dd>
              <strong>
                {change(worst.loss)}, {changeOf(worst.loss, worst.high)}
              </strong>
              {unit} {worst.from} to {worst.to}, counted from the high. Index fund at worst: {changeOf(worstIndex.loss, worstIndex.high)}.
            </dd>
          </div>
          <div>
            <dt className="over">Lowest value</dt>
            <dd>
              <strong>{euro(lowest)}</strong>
              {euro(room)} above your limit, which counts from what you put in.
            </dd>
          </div>
          <div>
            <dt className="over">Against an index fund</dt>
            <dd>
              <strong>{change(lead)}</strong>
              {lead > 0
                ? "One good sample proves nothing. See what has to hold below."
                : "Not good enough: condition 3 below would not hold."}
            </dd>
          </div>
        </dl>
      </section>
      <Orders setup={setup} answers={answers} onAnswer={onAnswer} />
      <Positions setup={setup} holdings={holdingsOf(setup, answers)} />
    </div>
  );
}

const result = (gain: number) =>
  gain === 0 ? "no gain" : `${euro(Math.abs(gain))} ${gain > 0 ? "up" : "down"}`;

const race = (lead: number) =>
  lead === 0
    ? "level with an index fund"
    : `${euro(Math.abs(lead))} ${lead > 0 ? "ahead of" : "behind"} an index fund`;
