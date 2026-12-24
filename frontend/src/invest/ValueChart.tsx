import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { AsTable } from "../lab/AsTable";
import { Mark } from "../lab/Mark";
import { change, changeOf, euro, type History, type Setup, type Stretch } from "./money";
import { SAMPLES } from "./samples";
import css from "./ValueChart.module.css";

const STEPS: Record<string, number> = {
  ArrowLeft: -1,
  ArrowDown: -1,
  ArrowRight: 1,
  ArrowUp: 1,
  PageDown: -10,
  PageUp: 10,
};

/** The scale has a line every 5%. */
const STEP = 5;

/**
 * The value over time, for the agents and for an index fund. The scale is in percent of the
 * money put in, so its shape does not depend on the amount. One moment is always read out
 * above the lines: the last one, or the one that is pointed at.
 */
export function ValueChart({
  setup,
  agents,
  index,
  worst,
}: History & { setup: Setup; worst: Stretch }) {
  const { amount, limit, style } = setup;
  const { unit, length } = SAMPLES[style];
  const [pointed, setPointed] = useState<number | null>(null);
  const moment = Math.min(pointed ?? length, length);

  const percent = (value: number) => ((value - amount) / amount) * 100;
  const all = [...agents, ...index].map(percent);
  const top = Math.ceil((Math.max(...all) + 1) / STEP) * STEP;
  const bottom = Math.min(-limit - 1, Math.min(...all) - 1);
  const y = (value: number) => ((top - value) / (top - bottom)) * 100;
  const x = (at: number) => (at / length) * 100;
  const line = (values: number[]) =>
    values.map((value, at) => `${at ? "L" : "M"}${x(at)} ${y(percent(value))}`).join("");

  const every = top + limit > 20 ? STEP * 2 : STEP;
  const ticks = [];
  for (let at = Math.floor(top / every) * every; at > -limit; at -= every) ticks.push(at);

  const now = { agents: agents[moment] ?? amount, index: index[moment] ?? amount };
  const read = (value: number) => `${euro(value)}, ${changeOf(value - amount, amount)}`;

  function follow({ clientX, currentTarget }: PointerEvent<HTMLElement>) {
    const { left, width } = currentTarget.getBoundingClientRect();
    if (width === 0) return;
    const at = Math.round(((clientX - left) / width) * length);
    setPointed(Math.min(length, Math.max(0, at)));
  }

  function step(event: KeyboardEvent) {
    const { key } = event;
    const by = STEPS[key];
    const next =
      key === "Home" ? 0 : key === "End" ? length : by === undefined ? null : moment + by;
    if (next === null) return;
    event.preventDefault();
    setPointed(Math.min(length, Math.max(0, next)));
  }

  return (
    <div>
      <dl className={css.read}>
        <div>
          <dt>
            <Mark look="first" /> The agents
          </dt>
          <dd>
            <strong>{euro(now.agents)}</strong> {changeOf(now.agents - amount, amount)}
          </dd>
        </div>
        <div>
          <dt>
            <Mark look="second" /> Index fund
          </dt>
          <dd>
            <strong>{euro(now.index)}</strong> {changeOf(now.index - amount, amount)}
          </dd>
        </div>
        <div className={css.when}>
          <dt className="unseen">Moment</dt>
          <dd>
            {unit} {moment}
          </dd>
        </div>
      </dl>
      <div className={css.chart}>
        {ticks.map((at) => (
          <span key={at} aria-hidden="true" className={css.tick} style={{ top: `${y(at)}%` }}>
            {at === 0 ? "Put in" : `${at > 0 ? "+" : "−"}${Math.abs(at)}%`}
          </span>
        ))}
        <div
          className={css.plot}
          role="slider"
          tabIndex={0}
          aria-label={`Value over time. Choose a ${unit.toLowerCase()}`}
          aria-valuemin={0}
          aria-valuemax={length}
          aria-valuenow={moment}
          aria-valuetext={`${unit} ${moment}: the agents ${read(now.agents)}. Index fund ${read(now.index)}`}
          onPointerDown={follow}
          onPointerMove={follow}
          onPointerLeave={({ pointerType }) => {
            // After a finger is lifted, its moment stays.
            if (pointerType !== "touch") setPointed(null);
          }}
          onBlur={() => {
            setPointed(null);
          }}
          onKeyDown={step}
        >
          {worst.loss < 0 && (
            <span
              className={css.worst}
              style={{ left: `${x(worst.from)}%`, width: `${x(worst.to - worst.from)}%` }}
            >
              <span>Worst stretch</span>
            </span>
          )}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((at) => (
              <path key={at} className={at === 0 ? css.zero : css.grid} d={`M0 ${y(at)}H100`} />
            ))}
            <path className={css.limit} d={`M0 ${y(-limit)}H100`} />
            <path className={css.index} d={line(index)} />
            <path className={css.agents} d={line(agents)} />
          </svg>
          <span className={css.limitName} style={{ top: `${y(-limit)}%` }}>
            Your limit, −{limit}%
          </span>
          {pointed !== null && <span className={css.cross} style={{ left: `${x(moment)}%` }} />}
          <span
            className={`${css.dot ?? ""} ${css.open ?? ""}`}
            style={{ left: `${x(moment)}%`, top: `${y(percent(now.index))}%` }}
          />
          <span
            className={css.dot}
            style={{ left: `${x(moment)}%`, top: `${y(percent(now.agents))}%` }}
          />
        </div>
      </div>
      <div className={css.scale} aria-hidden="true">
        <span>Start</span>
        <span>
          {unit} {length / 2}
        </span>
        <span>
          {unit} {length}
        </span>
      </div>
      <AsTable
        caption="Sample value of the play money over time"
        head={[unit, "The agents", "Change", "Index fund", "Change ", "Agents against index fund"]}
        rows={agents.map((value, at) => {
          const fund = index[at] ?? amount;
          return {
            key: String(at),
            cells: [
              at === 0 ? "Start" : `${unit} ${at}`,
              euro(value),
              changeOf(value - amount, amount),
              euro(fund),
              changeOf(fund - amount, amount),
              change(value - fund),
            ],
          };
        })}
      />
    </div>
  );
}
