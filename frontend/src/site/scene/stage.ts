import { scatter } from "../../lib/scatter";
import {
  clamp,
  easeBoth,
  easeOut,
  FIRST_FLIGHT,
  judgeAt,
  median,
  mix,
  progressAt,
  seat,
  timing,
  type Progress,
  type Seat,
  type Timing,
} from "./lock";

/**
 * Where everything in the lock scene is at a moment, in plain numbers. The drawing parts read
 * it once for each frame. The ball has the radius 1 and sits at 0, y points up, and z points
 * at the visitor.
 */
export type Kind = "pale" | "bull" | "bear";

export interface Spot {
  x: number;
  y: number;
  z: number;
}

export interface Item extends Spot {
  kind: Kind;
  size: number;
  alpha: number;
  spin: number;
}

export interface Agent extends Item {
  /** For a judge on the scale: how far it has flown there and how far it has dropped out */
  flight: number;
  out: number;
}

/** From an agent to the ball. Its claims fly along it. */
export interface Path {
  from: Spot;
  bend: Spot;
  to: Spot;
  kind: Kind;
  alpha: number;
}

export const TEAM: { name: string; kind: Kind }[] = [
  { name: "Filings", kind: "pale" },
  { name: "Bull", kind: "bull" },
  { name: "News", kind: "pale" },
  { name: "Bear", kind: "bear" },
  { name: "Numbers", kind: "pale" },
];
export const MOST_JUDGES = 25;
export const MOST_SHARDS = 48;

/** Seconds until the ball is glass again */
const REOPEN = 0.9;
const NEWS_FLIGHT = 0.3;
const NEWS = 1.2;
const REACH = 1 / 0.46;
const TILT = [0.34, -0.42, 0.95];
const SPEED = [0.32, -0.24, 0.18];

/** A point on one of the three orbits */
export function onOrbit(ring: number, angle: number): Spot {
  const radius = REACH * (0.76 + ring * 0.17);
  const tilt = TILT[ring] ?? 0;
  const depth = Math.sin(angle) * radius;
  const down = depth * Math.sin(tilt) * 0.62;
  return {
    x: Math.cos(angle) * radius * Math.cos(tilt * 0.35) - down * 0.25,
    y: -down,
    z: depth * Math.cos(tilt),
  };
}

const between = (a: Spot, b: Spot, share: number): Spot => ({
  x: mix(a.x, b.x, share),
  y: mix(a.y, b.y, share),
  z: mix(a.z, b.z, share),
});

export function along({ from, bend, to }: Path, u: number): Spot {
  return between(between(from, bend, u), between(bend, to, u), u);
}

interface Frame {
  width: number;
  height: number;
  narrow: boolean;
  /** The middle of the ball on the page, and its radius, in pixels */
  x: number;
  y: number;
  ball: number;
  /** Where the scale of the judges stands, and how far it goes up and down */
  scale: number;
  reach: number;
}

/**
 * The ball sits beside the text, or on phones between the links and the headline. The styles
 * of the still picture and of the hero have the same places.
 */
export function frameFor(width: number, height: number): Frame {
  if (width < 900) {
    const ball = width * 0.2;
    const reach = 1.3;
    const y = 138 + reach * ball;
    return { width, height, narrow: true, x: width * 0.46, y, ball, scale: 1.5, reach };
  }
  const y = height * 0.47;
  const ball = 0.46 * Math.min(width * 0.3, height * 0.45);
  const reach = Math.min((height * 0.4) / ball, 2.05, (y - 118) / ball);
  return { width, height, narrow: false, x: width * 0.68, y, ball, scale: 1.55, reach };
}

export class Stage {
  frame = frameFor(1440, 900);
  progress: Progress = { heat: 0, snap: 0, shell: 0 };
  agents: Agent[] = [];
  seats: Seat[] = [];
  answer = 50;
  /** The border between orange and blue, from -1 to 1 */
  level = 0;
  /** From 0 to 1: the way of the middle answer into the ball, and then around it */
  beam = 0;
  scaleAlpha = 0;
  /** How far the team has stepped back for the judges */
  back = 0;
  /** Seconds that the glass has boiled. It stands still once the answer is locked. */
  clock = 0;
  /** How far the visitor's pointer has turned the scene */
  turn = { x: 0, y: 0 };
  pointer = { x: 0, y: 0 };

  private orbit = 4.2;
  /** Seconds since the lock began, or -1 while they argue */
  private since = -1;
  private time: Timing = timing(5);
  private reopening: number | null = null;
  private next: number[] = [];
  private arrived: number[] = [];
  private news: { age: number; angle: number; kind: Kind }[] = [];

  constructor(answers: number[]) {
    this.next = answers;
    this.sitDown();
    this.advance(0);
  }

  /** New answers, or more judges. While a locked ball reopens, they wait. */
  setAnswers(answers: number[]) {
    this.next = answers;
    if (this.since < 0) this.sitDown();
  }

  lock() {
    if (this.reopening !== null) this.sitDown();
    this.reopening = null;
    this.since = 0;
  }

  reopen() {
    if (this.since < 0) return;
    this.news = [];
    this.reopening = 0;
  }

  throwNews() {
    const n = this.news.length + this.clock;
    this.news.push({
      age: 0,
      angle: 0.9 + scatter(n + 0.7) * 1.5,
      kind: this.news.length % 2 ? "bear" : "bull",
    });
  }

  get locked() {
    return this.reopening === null && this.since >= this.time.done;
  }

  /** The locked ball turns back into glass. */
  get reopens() {
    return this.reopening !== null;
  }

  /** Whether the next frame would look any different */
  get moving() {
    const { turn, pointer } = this;
    const turning = Math.abs(turn.x - pointer.x) + Math.abs(turn.y - pointer.y) > 0.002;
    return !this.locked || turning || this.news.length > 0;
  }

  advance(seconds: number) {
    this.passTime(seconds);
    const { time, frame } = this;
    const reopened = this.reopening === null ? 0 : easeBoth(this.reopening / REOPEN);
    const now = progressAt(this.since, time);
    this.progress = {
      heat: now.heat,
      snap: now.snap * (1 - reopened),
      shell: now.shell * (1 - reopened),
    };
    const { snap, shell } = this.progress;
    this.level = mix(Math.sin(this.clock * 0.7) * 0.16, this.answer / 50 - 1, snap);
    this.beam = clamp((this.since - time.snap + 0.18) / 0.36) * (1 - clamp(shell * 1.6));
    const arrived = this.since < 0 ? 0 : clamp((this.since - FIRST_FLIGHT) / 0.4);
    this.scaleAlpha = arrived * (1 - reopened) * (1 - 0.6 * shell);

    const px = (frame.narrow ? 0.72 : 1) / frame.ball;
    this.back = this.since < 0 ? 0 : clamp((this.since - 0.2) / 0.5) * (1 - reopened);
    const team = TEAM.map(({ kind }, i): Agent => {
      const spot = onOrbit(i % 3, -this.angle(i));
      const alpha = (1 - 0.72 * this.back) * this.besideTheNumber(spot);
      return { ...spot, kind, size: 54 * px, alpha, spin: 0, flight: 0, out: 0 };
    });
    const judges = this.seats.map((judge, i): Agent => {
      const now = judgeAt(this.since, i, judge, time);
      const flight = now.flight * (1 - reopened);
      const out = now.out * (1 - reopened);
      const spot = onOrbit((i + TEAM.length) % 3, -this.angle(i + TEAM.length));
      // A judge who joins later flies in from the side.
      const here = easeOut(((this.arrived[i] ?? 0) - 0.1) / 1.1);
      const away = { x: (frame.width - frame.x) / frame.ball + 0.4, y: spot.y, z: spot.z };
      const place = between(between(away, spot, here), this.placeOf(judge), flight);
      const leaving = i < this.next.length ? 0 : reopened;
      const alpha = (1 - 0.82 * out) * (1 - leaving) * this.besideTheNumber(place);
      const size = (frame.narrow ? 32 : 40) * px * (1 - 0.45 * out) * (1 + (judge.middle ? 0.35 * snap : 0));
      return { ...place, kind: "pale", size, alpha, spin: 0, flight, out };
    });
    this.agents = [...team, ...judges];
  }

  /** Where an answer stands on the scale. Many judges stand in three rows, the middle in front. */
  placeOf({ answer, rank, middle }: Seat): Spot {
    const { scale, reach, ball } = this.frame;
    const row = this.seats.length > 9 && !middle ? ((rank % 3) - 1) * (12 / ball) : 0;
    const met = middle ? mix(answer, this.answer, this.progress.snap) : answer;
    return { x: scale + row, y: (met / 50 - 1) * reach, z: 0 };
  }

  /** The ways of the claims from the team into the ball */
  paths(): Path[] {
    return this.agents.slice(0, TEAM.length).flatMap((agent) => {
      const far = Math.hypot(agent.x, agent.y, agent.z);
      const to = { x: agent.x / far, y: agent.y / far, z: agent.z / far };
      const half = between(agent, to, 0.5);
      const bend = { x: half.x - agent.y * 0.14, y: half.y + agent.x * 0.12, z: half.z };
      return { from: agent, bend, to, kind: agent.kind, alpha: agent.alpha };
    });
  }

  /** The claims on their way, and late news that finds the ball closed */
  shards(paths: Path[]): Item[] {
    const px = (this.frame.narrow ? 0.72 : 1) / this.frame.ball;
    const { snap } = this.progress;
    const claims = paths.flatMap((path, i) => {
      const many = path.kind === "pale" ? 4 : 10;
      return Array.from({ length: many }, (_, j): Item => {
        const u = (this.clock * 0.26 + j / many + scatter(i * 10 + j) * 0.12) % 1;
        const side = (scatter(i * 31 + j) - 0.5) * 0.16 * Math.sin(u * Math.PI);
        const spot = along(path, u);
        return {
          x: spot.x + side,
          y: spot.y + side * 0.8,
          z: spot.z + side,
          kind: path.kind,
          size: (path.kind === "pale" ? 4.5 : 7.5) * px * (0.7 + scatter(i * 7 + j) * 0.6),
          alpha: Math.sin(u * Math.PI) * (1 - snap),
          spin: this.clock * 2.4 + j * 2,
        };
      });
    });
    const news = this.news.map(({ age, angle, kind }): Item => {
      const hit = { x: Math.cos(angle) * 0.93, y: Math.sin(angle) * 0.93, z: 0.42 };
      const from = { x: Math.cos(angle) * 4.4, y: Math.sin(angle) * 4.4, z: 2 };
      const off = { x: Math.cos(angle - 0.9) * 3.4, y: Math.sin(angle - 0.9) * 3.4, z: 1.6 };
      const back = easeOut((age - NEWS_FLIGHT) / (NEWS - NEWS_FLIGHT));
      const spot =
        age < NEWS_FLIGHT ? between(from, hit, age / NEWS_FLIGHT) : between(hit, off, back);
      return { ...spot, kind, size: 15 * px * (1 - back * 0.4), alpha: 1 - back, spin: age * 9 };
    });
    return [...claims, ...news].slice(-MOST_SHARDS);
  }

  private passTime(seconds: number) {
    const { time } = this;
    if (this.since >= 0 && this.reopening === null) this.since += seconds;
    if (this.reopening !== null) {
      this.reopening += seconds;
      if (this.reopening >= REOPEN) {
        this.reopening = null;
        this.since = -1;
        this.sitDown();
      }
    }
    // The argument boils up, and then everything stops at once.
    const stopped = clamp((this.since - time.snap) / 0.4);
    const pace = this.since < 0 ? 1 : 1.9 * (1 - stopped);
    const reopening = this.reopening === null ? 0 : clamp(this.reopening / REOPEN);
    this.clock += seconds * Math.max(pace, reopening);
    this.orbit += seconds * Math.max(this.since < 0 ? 1 : 1 - this.since / 2.2, reopening, 0);
    this.arrived = this.arrived.map((age) => age + seconds);
    this.news = this.news
      .map((news) => ({ ...news, age: news.age + seconds }))
      .filter(({ age }) => age < NEWS);
    const follow = 1 - Math.exp(-seconds * 4);
    this.turn.x = mix(this.turn.x, this.pointer.x, follow);
    this.turn.y = mix(this.turn.y, this.pointer.y, follow);
  }

  private sitDown() {
    // The first judges are there from the start. Only those who join later fly in.
    const first = this.arrived.length === 0;
    this.arrived = this.next.map((_, i) => this.arrived[i] ?? (first ? Infinity : 0));
    this.seats = seat(this.next);
    this.answer = median(this.next);
    this.time = timing(this.next.length);
  }

  private angle(agent: number) {
    return agent * 2.399 + this.orbit * (SPEED[agent % 3] ?? 0);
  }

  /** The locked number stays free: who hangs before it fades away. */
  private besideTheNumber({ x, y, z }: Spot): number {
    if (z < 0) return 1;
    return 1 - this.progress.shell * clamp((1.3 - Math.hypot(x, y)) / 0.25);
  }
}
