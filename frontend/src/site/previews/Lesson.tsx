import { cx } from "../cx";
import { ErrorBar, vars } from "../ErrorBar";
import { useBeats } from "../motion";
import { BEAT, during, Preview } from "./Preview";
import css from "./Preview.module.css";

const REASONS = ["Prices held up", "Costs came down", "Weak sales in China"];
const CAUSE = 2;
const CALL = { name: "Sample Motors", chance: 71, beat: false };

export function Lesson() {
  const [ref, beat] = useBeats(BEAT, 5);
  const t = beat % 9;
  const on = (from: number) => during(t, from, 8);
  return (
    <Preview
      area={ref}
      shows="A forecast of 71 percent turns out wrong. The cause is found and becomes an idea to test."
    >
      <div className={css.error}>
        <ErrorBar call={CALL} said known={on(1)} />
      </div>
      <div className={css.chips}>
        {REASONS.map((reason, i) => (
          <span
            key={reason}
            className={cx(
              css.chip,
              on(2) && css.on,
              on(3) && (i === CAUSE ? css.cause : css.other),
            )}
            style={vars({ "--wait": t === 2 ? `${i * 120}ms` : "0ms" })}
          >
            {reason}
          </span>
        ))}
      </div>
      <p className={cx(css.idea, on(4) && css.on)}>
        <strong>Idea for the Lab</strong>
        Give the numbers analyst order data from China.
      </p>
    </Preview>
  );
}
