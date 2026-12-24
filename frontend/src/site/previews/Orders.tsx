import { cx } from "../cx";
import { useBeats } from "../motion";
import { BEAT, during, Preview } from "./Preview";
import css from "./Preview.module.css";

const CONDITIONS = [
  "200 scored live forecasts",
  "Clearly better than both baselines",
  "Paper portfolio ahead of index funds",
  "A fixed loss limit",
];

export function Orders() {
  const [ref, beat] = useBeats(BEAT, 6);
  const t = beat % 11;
  const approved = t >= 8;
  return (
    <Preview
      area={ref}
      shows="Four conditions are ticked one by one. Then an order appears and waits for approval."
    >
      <ul className={css.checks}>
        {CONDITIONS.map((condition, i) => (
          <li key={condition} className={cx(during(t, i + 1, 10) && css.met)}>
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path d="M3 8.5l3.2 3L13 4.8" />
            </svg>
            {condition}
          </li>
        ))}
      </ul>
      <div className={cx(css.order, during(t, 5, 10) && css.on)}>
        <span>
          <strong>Buy 3 Example AG</strong>
          About €146, {approved ? "approved by you" : "waiting for you"}
        </span>
        <span className={cx(css.approve, t === 7 && css.pressed, approved && css.approved)}>
          {approved ? "Approved" : "Approve"}
        </span>
      </div>
    </Preview>
  );
}
