import type { Scene } from "../samples";
import { median, seat } from "./lock";
import css from "./StillScene.module.css";
import { onOrbit, TEAM } from "./stage";

const REACH = 1.5;
const SCALE = 1.55;

/**
 * The end of the lock scene as a drawing: for visitors who prefer no motion, and where 3D
 * does not work. The ball has the radius 1 and sits at 0. Here y points down.
 */
export function StillScene({ sample: { answers } }: { sample: Scene }) {
  const locked = median(answers);
  const height = (answer: number) => -(answer / 50 - 1) * REACH;
  const level = height(locked) / REACH;
  const half = Math.sqrt(1 - level * level);
  return (
    <svg className={css.still} viewBox="-2.7 -2.35 5.4 4.7" aria-hidden="true">
      <defs>
        <radialGradient id="ball" cx="0.34" cy="0.24" r="0.82">
          <stop offset="0" className={css.light} />
          <stop offset="0.36" className={css.lit} />
          <stop offset="0.7" className={css.shade} />
          <stop offset="1" className={css.dark} />
        </radialGradient>
        {(["pale", "bull", "bear"] as const).map((kind) => (
          <radialGradient key={kind} id={kind}>
            <stop offset="0" className={css[kind]} stopOpacity="0.7" />
            <stop offset="0.4" className={css[kind]} stopOpacity="0.2" />
            <stop offset="1" className={css[kind]} stopOpacity="0" />
          </radialGradient>
        ))}
      </defs>

      {[0, 1, 2].map((ring) => (
        <polyline key={ring} className={css.orbit} points={orbit(ring)} />
      ))}
      {TEAM.map(({ name, kind }, i) => {
        const { x, y } = onOrbit(i % 3, SEATS[i] ?? 0);
        return (
          <g key={name} transform={`translate(${x} ${-y})`} className={css[kind]}>
            <circle r="0.2" fill={`url(#${kind})`} />
            <circle r="0.034" />
            <text y="0.16" className={css.name}>
              {name}
            </text>
          </g>
        );
      })}

      <circle r="1" fill="url(#ball)" />
      <path className={css.seam} d={`M ${-half} ${level} Q 0 ${level - 0.03} ${half} ${level}`} />
      <text y="0.29" className={css.number}>
        {locked}%
      </text>
      <text y="0.53" className={css.caption}>
        chance of a beat
      </text>

      <line className={css.scale} x1={SCALE} x2={SCALE} y1={-REACH} y2={REACH} />
      <text x={SCALE} y={-REACH - 0.1} className={css.name}>
        Sure beat
      </text>
      <text x={SCALE} y={REACH + 0.17} className={css.name}>
        Sure miss
      </text>
      {seat(answers).map(({ answer, rank, middle }) => (
        <g
          key={rank}
          transform={`translate(${SCALE} ${height(answer)})`}
          className={middle ? css.middle : css.out}
        >
          {middle && <circle r="0.2" fill="url(#pale)" />}
          <circle r={middle ? 0.05 : 0.024} />
          <text x={rank % 2 ? -0.13 : 0.13} y="0.027" className={rank % 2 ? css.left : css.right}>
            {answer}%
          </text>
        </g>
      ))}
    </svg>
  );
}

/** Where the team stands on its orbits, so that nobody covers the ball or the scale */
const SEATS = [2.4, -0.9, -1.25, 3.6, -0.35];

function orbit(ring: number): string {
  return Array.from({ length: 73 }, (_, i) => {
    const { x, y } = onOrbit(ring, (i / 72) * Math.PI * 2);
    return `${x.toFixed(3)},${(-y).toFixed(3)}`;
  }).join(" ");
}
