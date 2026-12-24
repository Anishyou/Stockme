import { useId } from "react";
import css from "./Landscape.module.css";
import { DASHES } from "./paint";
import type { Picture } from "./picture";
import type { Spot, View } from "./view";

const round = (x: number) => Math.round(x * 10) / 10;
const trace = (points: Spot[]) => points.map(({ x, y }) => `${round(x)},${round(y)}`).join(" ");

/** A picture as a drawing: for visitors who prefer no motion, and where a canvas does not work */
export function Still({
  picture: { ridges, lines, dots, labels },
  view,
}: {
  picture: Picture;
  view: View;
}) {
  const id = useId();
  return (
    <svg className={css.landscape} viewBox={`0 0 ${view.width} ${view.height}`} aria-hidden="true">
      {ridges.map(({ points, width, alpha, haze, top, foot, floor }, i) => {
        const [first, last] = [points[0], points.at(-1)];
        const ground = `${trace(points)} ${round(last?.x ?? 0)},${round(floor)} ${round(first?.x ?? 0)},${round(floor)}`;
        return (
          <g key={i} className={css.white}>
            <linearGradient
              id={`${id}${i}`}
              gradientUnits="userSpaceOnUse"
              x1="0"
              x2="0"
              y1={top}
              y2={foot}
            >
              <stop offset="0" stopColor="currentColor" stopOpacity={haze} />
              <stop offset="1" stopColor="currentColor" stopOpacity="0" />
            </linearGradient>
            <polyline
              points={trace(points)}
              stroke="currentColor"
              strokeWidth={width * 2}
              opacity={alpha}
            />
            <polygon points={ground} className={css.ground} />
            <polygon points={ground} fill={`url(#${id}${i})`} />
          </g>
        );
      })}
      {lines.map(({ points, width, alpha, tone, dashed }, i) => (
        <polyline
          key={i}
          className={css[tone]}
          points={trace(points)}
          stroke="currentColor"
          strokeWidth={width}
          strokeDasharray={dashed ? DASHES.join(" ") : undefined}
          opacity={alpha}
        />
      ))}
      {dots.map(({ x, y, r, alpha, tone }, i) => (
        <circle
          key={i}
          className={css[tone]}
          cx={x}
          cy={y}
          r={r}
          fill="currentColor"
          opacity={alpha}
        />
      ))}
      {labels.map(({ text, x, y, side }) => (
        <text
          key={text}
          className={css.label}
          x={x}
          y={y}
          textAnchor={side}
          dominantBaseline="central"
        >
          {text}
        </text>
      ))}
    </svg>
  );
}
