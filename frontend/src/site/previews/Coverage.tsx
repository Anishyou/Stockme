import { cx } from "../cx";
import { vars } from "../ErrorBar";
import { useBeats } from "../motion";
import { BEAT, Preview } from "./Preview";
import css from "./Preview.module.css";

/** Each dot is 20 stocks, so 40 by 10 dots are 8,000. */
const STAGES = [
  { stocks: "20", what: "10 US and 10 German", wide: 1, high: 1 },
  { stocks: "100", what: "across both countries", wide: 5, high: 1 },
  {
    stocks: "8,000",
    what: "and more: any stock on Scalable Capital, on request",
    wide: 40,
    high: 10,
  },
] as const;

export function Coverage() {
  const [ref, beat] = useBeats(BEAT, 6);
  const t = beat % 9;
  const { stocks, what, wide, high } = STAGES[t < 3 ? 0 : t < 5 ? 1 : 2];
  return (
    <Preview
      area={ref}
      caption="Each dot is 20 stocks"
      shows="A field of dots lights up: first 20 stocks, then 100, then 8,000."
    >
      <div className={css.wide}>
        <div className={css.field}>
          <div className={css.dots} />
          <div
            className={cx(css.dots, css.lit)}
            style={vars({ "--wide": `${wide * 2.5}%`, "--high": `${high * 10}%` })}
          />
        </div>
      </div>
      <p className={css.stocks}>
        <strong>{stocks}</strong>
        {what}
      </p>
    </Preview>
  );
}
