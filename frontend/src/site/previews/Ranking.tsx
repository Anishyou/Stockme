import { cx } from "../cx";
import { vars } from "../ErrorBar";
import { useBeats } from "../motion";
import { BEAT, Preview } from "./Preview";
import css from "./Preview.module.css";

/** The number of results, and the average error of models A to D after them */
const STEPS: [number, number[]][] = [
  [12, []],
  [18, []],
  [24, []],
  [30, [0.189, 0.196, 0.186, 0.2]],
  [36, [0.183, 0.194, 0.187, 0.198]],
  [42, [0.183, 0.19, 0.178, 0.204]],
  [48, [0.181, 0.191, 0.177, 0.199]],
  [54, [0.179, 0.188, 0.18, 0.197]],
];

export function Ranking() {
  const [ref, beat] = useBeats(BEAT, 6);
  const [results, errors] = STEPS[Math.min(beat % 10, STEPS.length - 1)] ?? [0, []];
  const ranked = [...errors].sort((a, b) => a - b);
  return (
    <Preview area={ref} shows="Four models change places as more results arrive.">
      <p className={css.head}>
        <span>{ranked.length > 0 ? "Average error, lower is better" : "Too early to rank"}</span>
        <strong>{results} results</strong>
      </p>
      <div className={css.models}>
        {["A", "B", "C", "D"].map((name, i) => {
          const error = errors[i];
          const place = error === undefined ? i : ranked.indexOf(error);
          return (
            <div
              key={name}
              className={cx(
                css.model,
                error === undefined && css.waiting,
                error !== undefined && place === 0 && css.first,
              )}
              style={vars({ "--place": place })}
            >
              <span>Model {name}</span>
              <span>{error?.toFixed(3) ?? "waiting"}</span>
            </div>
          );
        })}
      </div>
    </Preview>
  );
}
