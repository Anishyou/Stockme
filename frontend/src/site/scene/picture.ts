import { scatter } from "../../lib/scatter";
import { clamp, easeBoth, judgeAt, median, mix, runAt, seat, timing } from "./lock";
import type { Story } from "./story";
import { heightOf, type Spot, type View } from "./view";

export type Tone = "white" | "bull" | "bear";

/** The price of another share in the distance, with its ground in front of what lies behind it */
export interface Ridge {
  points: Spot[];
  width: number;
  alpha: number;
  /** How much lighter than the panel its ground begins, and where that ends */
  haze: number;
  top: number;
  foot: number;
  /** Below this, the next ridge covers it anyway. */
  floor: number;
}

export interface Line {
  points: Spot[];
  width: number;
  alpha: number;
  tone: Tone;
  /** A line of dashes is a chance, not a price. */
  dashed?: boolean;
}

export interface Dot extends Spot {
  r: number;
  alpha: number;
  tone: Tone;
  /** An answer in the dot, and how clear it is */
  text?: string;
  clear?: number;
}

/** A word that goes with a line */
export interface Label extends Spot {
  text: string;
  /** Whether `x` is where it begins or where it ends */
  side: "start" | "end";
}

/** Everything in the panel in the order in which it is drawn. A canvas and an SVG can show it. */
export interface Picture {
  ridges: Ridge[];
  lines: Line[];
  dots: Dot[];
  labels: Label[];
}

/** With more judges than this, the numbers in the dots would cover each other. */
const MOST_NUMBERS = 5;

/** A number between -1 and 1 that wanders smoothly with `x` */
function wander(x: number, seed: number): number {
  const at = Math.floor(x);
  const t = x - at;
  const here = scatter(at + seed * 57.3);
  const next = scatter(at + 1 + seed * 57.3);
  return mix(here, next, t * t * (3 - 2 * t)) * 2 - 1;
}

/** The close of one day, between about -1 and 1: long moves, short moves and noise */
const close = (day: number, seed: number) =>
  wander(day / 11, seed) * 0.55 +
  wander(day / 4, seed + 1) * 0.3 +
  (scatter(day + seed * 91) - 0.5) * 0.62;

/** How far a close can be from the middle */
const HIGHEST = 1.2;

/**
 * Prices from the right edge to the left. New days come in at the right, so all of it moves
 * to the left by `days`.
 */
function prices(
  right: number,
  left: number,
  gap: number,
  days: number,
  at: (day: number, x: number) => number,
) {
  const today = Math.floor(days);
  const part = days - today;
  const points: Spot[] = [];
  const first = at(today, right);
  points.push({ x: right, y: mix(first, at(today + 1, right), part) });
  for (let day = today, x = right - part * gap; ; day--, x -= gap) {
    if (x < right) points.push({ x, y: at(day, x) });
    if (x < left) return points;
  }
}

function ridges({ width, height, narrow, distance, scale }: View, drift: number): Ridge[] {
  const last = narrow ? 5 : 7;
  const far = narrow ? 14 : 20;
  const room = height - distance;
  const swingOf = (near: number) => mix(far, room * 0.24, near);
  const homeOf = (near: number) => distance + far * HIGHEST + (room - far) * near ** 1.4 * 0.84;
  return Array.from({ length: last + 1 }, (_, i) => {
    const near = i / last;
    const next = (i + 1) / last;
    const home = homeOf(near);
    const swing = swingOf(near);
    const gap = mix(narrow ? 6 : 10, narrow ? 28 : 54, near ** 1.3);
    const days = 300 + i * 40 + (drift * mix(3, 13, near)) / gap;
    return {
      points: prices(width + gap, -gap, gap, days, (day) =>
        Math.max(distance, home - close(day, i + 3) * swing),
      ),
      // Beside a question the distance is quiet.
      width: scale ? 1 : mix(1, 1.9, near),
      alpha: scale ? 0.25 : mix(0.42, 0.72, near),
      haze: scale ? mix(0.07, 0.04, near) : mix(0.2, 0.1, near),
      top: home - swing,
      foot: home + mix(90, 190, near),
      floor: i === last ? height : Math.min(height, homeOf(next) + swingOf(next) * HIGHEST),
    };
  });
}

/** The line in front: the price of the share that the question is about */
function share(view: View, trade: number): Spot[] {
  const { tip, low, below, beside, bar, narrow, scale } = view;
  const swing = narrow ? 20 : Math.min(56, (bar - below) * 0.26);
  // It climbs slowly under the words, and faster beside them.
  const foot = narrow ? 0 : beside + 10;
  const step = narrow ? low : Math.min(low, below + 60);
  const home = (x: number) =>
    x > foot
      ? mix(tip.y, step, easeBoth((tip.x - x) / (tip.x - foot)))
      : mix(step, low, easeBoth((foot - x) / (foot * 0.75)));
  return prices(tip.x, -40, narrow ? 13 : 23, 200 + trade * 0.55, (day, x) => {
    if (!scale) return low - close(day, 1) * swing;
    const y = home(x) - close(day, 1) * swing * mix(0.15, 1, clamp((tip.x - x) / 200));
    // It never runs through the words.
    return x < beside + 24 ? Math.max(y, below + 26) : y;
  });
}

const STEPS = 12;

/** From today to an answer, as jagged as the prices before */
function way(from: Spot, to: Spot, seed: number, rough: number, time: number): Spot[] {
  return Array.from({ length: STEPS + 1 }, (_, k) => {
    const u = k / STEPS;
    const loose = Math.sin(Math.PI * u) * rough;
    const jag = (scatter(seed * 31 + k) - 0.5) * 1.5 + wander(time * 0.5 + k * 3.7, seed) * 0.4;
    return { x: mix(from.x, to.x, u), y: mix(from.y, to.y, u) + jag * loose };
  });
}

/** The first part of a line. `part` runs from 0 to 1. */
function begin(points: Spot[], part: number): Spot[] {
  const end = clamp(part) * (points.length - 1);
  const whole = Math.floor(end);
  const [a, b] = [points[whole], points[whole + 1]];
  if (!a || !b) return points;
  return [
    ...points.slice(0, whole + 1),
    { x: mix(a.x, b.x, end - whole), y: mix(a.y, b.y, end - whole) },
  ];
}

const bright = (points: Spot[], alpha: number): Line[] => [
  { points, width: 13, alpha: alpha * 0.26, tone: "white" },
  { points, width: 4.2, alpha, tone: "white" },
];

/** Bull and bear, the judges between them, and at the end one locked answer */
function answers(
  view: View,
  from: Spot,
  {
    given,
    since,
    time,
    joined = 1,
  }: { given: number[]; since: number; time: number; joined?: number },
  there: number,
): Pick<Picture, "lines" | "dots"> {
  const { scale, narrow } = view;
  const lines: Line[] = [];
  const dots: Dot[] = [];
  if (!scale || there <= 0) return { lines, dots };
  const clock = timing(given.length);
  const rough = narrow ? 14 : 30;
  const spot = (chance: number, aside = 0) => ({ x: scale.x + aside, y: heightOf(view, chance) });

  // The two sides step back as soon as the judges speak.
  const talk = there * (1 - clamp(since / 0.6));
  if (talk > 0) {
    for (const [tone, chance, seed] of [
      ["bull", 86, 5],
      ["bear", 14, 6],
    ] as const) {
      const end = spot(chance + wander(time * 0.45, seed) * 5);
      lines.push({ points: way(from, end, seed, rough, time), width: 3, alpha: talk, tone });
      dots.push({ ...end, r: 7, alpha: talk, tone });
    }
  }

  const count = given.length;
  const locked = median(given);
  const runs = runAt(since, clock);
  let lead = 0;
  seat(given).forEach((judge, i) => {
    const seen = i === count - 1 ? there * joined : there;
    const { given: sure, out } = judgeAt(since, i, judge, clock);
    if (judge.middle) lead = i;
    // Until a judge answers, it leans now to one side and now to the other.
    const leaning = 50 + wander(time * 0.4 + i * 5.1, i + 11) * 27;
    const chance = mix(
      leaning,
      judge.middle ? mix(judge.answer, locked, runs) : judge.answer,
      sure,
    );
    const side = narrow ? 13 : 19;
    const aside = (judge.rank % 2 ? side : -side) * sure * (judge.middle ? 1 - runs : 1);
    const end = spot(chance, aside * (count > 1 ? 1 : 0));
    const crowd = mix(1, 0.55, clamp((count - 5) / 12));
    lines.push({
      points: way(from, end, i + 20, rough, time),
      width: 1.6,
      alpha: seen * mix(mix(0.6, 0.85, sure) * crowd, 0.24, out) * (judge.middle ? 1 - runs : 1),
      tone: "white",
    });
    const numbered = count <= MOST_NUMBERS;
    const large = numbered ? (narrow ? 12 : 15) : narrow && count > 12 ? 4 : 7;
    dots.push({
      ...end,
      r: mix(mix(3.5, large, sure), 5, out),
      alpha: seen * mix(1, 0.4, out),
      tone: "white",
      ...(numbered && {
        text: String(judge.answer),
        clear: clamp(sure * 4 - 3) * (1 - clamp(out * 3)),
      }),
    });
  });

  if (runs > 0) {
    const end = spot(locked);
    lines.push({
      points: begin(way(from, end, lead + 20, rough, time), runs),
      width: 3,
      alpha: there,
      tone: "white",
      dashed: true,
    });
    const lands = clamp(runs * 6 - 5);
    dots.push({ ...end, r: 24, alpha: there * 0.28 * lands, tone: "white" });
    dots.push({ ...end, r: 12, alpha: there * lands, tone: "white" });
  }
  return { lines, dots };
}

/** What the white line is, and where it ends. The words go along with it. */
function labels({ narrow, beside, bar, rim, scale }: View, line: Spot[]): Label[] {
  const tip = line[0];
  if (!tip || !scale) return [];
  const today: Label = {
    text: "Today",
    x: tip.x + (narrow ? 8 : 4),
    y: tip.y - (narrow ? 19 : 24),
    side: "end",
  };
  const x = narrow ? rim : beside * 0.12 + 12;
  const wide = narrow ? 74 : 120;
  const near = line.filter((spot) => spot.x > x - 30 && spot.x < x + wide + 30).map(({ y }) => y);
  // On phones there is room for it above the line, in two rows. Else the words stand there.
  if (narrow) {
    const y = Math.max(Math.min(...near) - 18, tip.y);
    return [
      { text: "Share price", x, y: y - 17, side: "start" },
      { text: "so far", x, y, side: "start" },
      today,
    ];
  }
  return [
    { text: "Share price so far", x, y: Math.min(Math.max(...near) + 24, bar - 16), side: "start" },
    today,
  ];
}

export function picture(story: Story, view: View): Picture {
  const { drift, trade, since, rest, before, joined, answers: given } = story;
  const old = easeBoth(rest);
  let line = share(view, trade);
  if (before && old > 0) {
    // The price of the last share turns into that of the next one.
    const last = share(view, before.trade);
    line = line.map(({ x, y }, i) => ({ x, y: mix(y, last[i]?.y ?? y, old) }));
  }
  const tip = line[0] ?? view.tip;
  const now = answers(view, tip, { given, since, time: trade, joined }, 1 - old);
  const gone =
    before && old > 0
      ? answers(view, tip, { given: before.answers, since: 99, time: before.trade }, old)
      : { lines: [], dots: [] };
  const { scale } = view;
  return {
    ridges: ridges(view, drift),
    lines: [
      ...(scale
        ? [
            {
              points: [
                { x: scale.x, y: scale.top },
                { x: scale.x, y: scale.bottom },
              ],
              width: 1.5,
              alpha: 0.6,
              tone: "white" as const,
            },
          ]
        : []),
      ...gone.lines,
      ...now.lines,
      ...bright(line, 1),
    ],
    dots: [
      ...(scale ? [{ ...tip, r: 7, alpha: 1, tone: "white" as const }] : []),
      ...gone.dots,
      ...now.dots,
    ],
    labels: labels(view, line),
  };
}
