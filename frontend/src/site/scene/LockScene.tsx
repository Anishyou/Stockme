import { createRoot, extend, useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState, type RefObject } from "react";
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  InstancedMesh,
  LineSegments,
  Mesh,
  OctahedronGeometry,
  PerspectiveCamera,
  PlaneGeometry,
  Points,
  ShaderMaterial,
  SphereGeometry,
  Vector3,
} from "three";
import { cx } from "../cx";
import { median } from "./lock";
import css from "./LockScene.module.css";
import { loadFonts } from "./number";
import { paceKeeper } from "./pace";
import { frameFor, Stage, TEAM, type Spot } from "./stage";
import { readColour, World } from "./World";

// Only what the scene uses, so that the rest of three.js stays out of the bundle.
extend({
  BufferAttribute,
  BufferGeometry,
  InstancedMesh,
  LineSegments,
  Mesh,
  OctahedronGeometry,
  PlaneGeometry,
  Points,
  ShaderMaterial,
  SphereGeometry,
});

export type Phase = "arguing" | "locking" | "locked";

interface Props {
  answers: number[];
  phase: Phase;
  /** Pieces of late news thrown so far */
  news: number;
  /** Whether it may move. Otherwise it keeps its last picture and draws nothing. */
  running: boolean;
  onReady: () => void;
  onLocked: () => void;
  /** It cannot be drawn here, or only too slowly. */
  onFail: () => void;
}

/** From the visitor to the ball, in radii of the ball */
const DISTANCE = 7.8;
/** Sharper than this only costs time: the text is not part of the picture. */
const MOST_DENSITY = 1.5;
/** With more judges than this, and on phones, only the middle answer has room for its number. */
const MOST_LABELS = 5;

/** The lock scene in 3D. This file and three.js load after the text of the page. */
export default function LockScene(props: Props) {
  const { answers, phase, news, running } = props;
  const [stage] = useState(() => new Stage(answers));
  const host = useRef<HTMLDivElement>(null);
  const [labels] = useState(() => new Map<string, HTMLElement>());
  const redraw = useRef<(() => void) | null>(null);
  const [drawn, setDrawn] = useState(false);

  // What the scene needs from the page while it draws, always the latest
  const page = useRef({ ...props, labels });
  useEffect(() => {
    page.current = { ...props, labels };
    redraw.current?.();
  });

  useEffect(() => {
    const place = host.current;
    if (!place) return;
    return draw(place, stage, page, {
      ready: (again) => {
        redraw.current = again;
        setDrawn(true);
        page.current.onReady();
      },
      failed: () => {
        page.current.onFail();
      },
    });
  }, [stage]);

  const said = answers.join();
  useEffect(() => {
    stage.setAnswers(said.split(",").map(Number));
  }, [stage, said]);

  useEffect(() => {
    if (phase === "locking") stage.lock();
    if (phase === "arguing") stage.reopen();
  }, [stage, phase]);

  useEffect(() => {
    if (news > 0) stage.throwNews();
  }, [stage, news]);

  // The scene turns a little after the pointer, which shows how deep it is.
  useEffect(() => {
    const area = host.current?.closest("section");
    if (!area || !running) return;
    const follow = ({ clientX, clientY, pointerType }: PointerEvent) => {
      if (pointerType === "touch") return;
      const box = area.getBoundingClientRect();
      stage.pointer.x = (clientX - box.left) / box.width - 0.5;
      stage.pointer.y = (clientY - box.top) / box.height - 0.5;
      redraw.current?.();
    };
    area.addEventListener("pointermove", follow);
    return () => {
      area.removeEventListener("pointermove", follow);
    };
  }, [stage, running]);

  const label = (name: string, text: string, look?: string) => (
    <span
      key={name}
      className={cx(css.label, look)}
      ref={(element) => {
        if (element) labels.set(name, element);
        return () => {
          labels.delete(name);
        };
      }}
    >
      {text}
    </span>
  );

  return (
    <div className={cx(css.scene, drawn && css.drawn)} aria-hidden="true">
      <div ref={host} className={css.canvas} />
      {TEAM.map(({ name }) => label(name, name))}
      {label("high", "Sure beat")}
      {label("low", "Sure miss")}
      {answers.length <= MOST_LABELS &&
        answers.map((answer, i) =>
          label(`judge ${i}`, `${answer}%`, answer === median(answers) ? css.middle : undefined),
        )}
      {label("answer", `${median(answers)}%`, css.middle)}
      {label("question", "Will it beat?", css.question)}
    </div>
  );
}

type Page = RefObject<Props & { labels: Map<string, HTMLElement> }>;

/** Starts the drawing in a canvas of its own. Gives back a way to end it. */
function draw(
  place: HTMLElement,
  stage: Stage,
  page: Page,
  tell: { ready: (redraw: () => void) => void; failed: () => void },
): () => void {
  const canvas = document.createElement("canvas");
  place.append(canvas);
  const root = createRoot(canvas);
  const camera = new PerspectiveCamera();
  let over = false;

  const size = () => ({
    width: Math.max(1, place.clientWidth),
    height: Math.max(1, place.clientHeight),
    top: 0,
    left: 0,
  });
  const look = () => {
    const { width, height } = size();
    stage.frame = frameFor(width, height);
    aim(camera, stage);
    return { width, height };
  };
  const fail = () => {
    if (!over) tell.failed();
  };

  const start = async () => {
    look();
    await Promise.all([
      loadFonts(),
      root.configure({
        gl: { canvas, antialias: true, alpha: false, powerPreference: "high-performance" },
        camera: Object.assign(camera, { manual: true }),
        dpr: Math.min(window.devicePixelRatio, MOST_DENSITY),
        size: size(),
        frameloop: "demand",
        flat: true,
        linear: true,
      }),
    ]);
    if (over) return undefined;
    const store = root.render(<Scene stage={stage} page={page} onSlow={fail} />);
    store.getState().gl.setClearColor(new Color(...readColour("--night")));
    return store;
  };

  let watcher: ResizeObserver | undefined;
  start()
    .then((store) => {
      if (!store) return;
      const redraw = () => {
        store.getState().invalidate();
      };
      watcher = new ResizeObserver(() => {
        const { width, height } = look();
        store.getState().setSize(width, height);
        redraw();
      });
      watcher.observe(place);
      tell.ready(redraw);
    })
    .catch(fail);
  canvas.addEventListener("webglcontextlost", fail);

  return () => {
    over = true;
    watcher?.disconnect();
    canvas.removeEventListener("webglcontextlost", fail);
    root.unmount();
    canvas.remove();
  };
}

/** The camera looks at the ball. The picture is moved instead, so that the ball stays round. */
function aim(camera: PerspectiveCamera, { frame, turn }: Stage) {
  const { width, height, x, y, ball } = frame;
  camera.fov = (Math.atan(height / ball / 2 / DISTANCE) * 360) / Math.PI;
  camera.aspect = width / height;
  camera.near = 0.5;
  camera.far = 40;
  camera.setViewOffset(width, height, width / 2 - x, height / 2 - y, width, height);
  camera.position.set(turn.x * 1.5, -turn.y * 1.1, DISTANCE);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
}

function Scene({ stage, page, onSlow }: { stage: Stage; page: Page; onSlow: () => void }) {
  const [pace] = useState(paceKeeper);
  /** The last frame asked for this one. Otherwise nothing was drawn in between. */
  const follows = useRef(false);

  // Comes first (-1), so that all parts draw the same moment.
  useFrame((three, seconds) => {
    const { running, phase, onLocked } = page.current;
    // After a pause the time since the last frame says nothing.
    stage.advance(running ? Math.min(seconds, 0.05) : 0);
    aim(three.camera as PerspectiveCamera, stage);
    placeLabels(stage, three.camera as PerspectiveCamera, page.current.labels);
    if (phase === "locking" && stage.locked) onLocked();
    const goesOn = running && stage.moving;
    if (goesOn) {
      three.invalidate();
      const verdict = pace(seconds, follows.current);
      if (verdict === "coarser" && three.viewport.dpr > 1) three.setDpr(1);
      if (verdict === "too slow") onSlow();
    }
    follows.current = goesOn;
  }, -1);
  return <World stage={stage} />;
}

const spot = new Vector3();

/** The words are part of the page, so they stay sharp. Only their places come from the scene. */
function placeLabels(stage: Stage, camera: PerspectiveCamera, labels: Map<string, HTMLElement>) {
  const { frame, progress, agents, scaleAlpha } = stage;
  const put = (name: string, at: Spot, dx: number, dy: number, alpha: number) => {
    const element = labels.get(name);
    if (!element) return;
    element.style.opacity = alpha.toFixed(3);
    if (alpha <= 0) return;
    spot.set(at.x, at.y, at.z).project(camera);
    const x = ((spot.x + 1) / 2) * frame.width + dx;
    const y = ((1 - spot.y) / 2) * frame.height + dy;
    element.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
  };

  const names = frame.narrow ? 0 : 1 - stage.back;
  TEAM.forEach(({ name }, i) => {
    const agent = agents[i];
    if (!agent) return;
    // Behind the ball there is nothing to name.
    const hidden = agent.z < 0 && Math.hypot(agent.x, agent.y) < 1.15;
    put(name, agent, 0, 26, hidden ? 0 : names * (0.75 + agent.z * 0.1));
  });
  put("high", { x: frame.scale, y: frame.reach, z: 0 }, 0, -16, Math.min(1, scaleAlpha * 1.7));
  put("low", { x: frame.scale, y: -frame.reach, z: 0 }, 0, 16, Math.min(1, scaleAlpha * 1.7));
  const crowded = frame.narrow || stage.seats.length > MOST_LABELS;
  stage.seats.forEach((seat, i) => {
    const judge = agents[TEAM.length + i];
    if (!judge) return;
    const there = crowded || stage.reopens ? 0 : Math.max(0, judge.flight - 0.9) * 10;
    put(`judge ${i}`, judge, seat.rank % 2 ? -30 : 30, 0, there * (1 - 0.55 * judge.out));
  });
  const height = (stage.answer / 50 - 1) * frame.reach;
  const answer = crowded && !stage.reopens ? progress.snap : 0;
  put("answer", { x: frame.scale, y: height, z: 0 }, 32, 0, answer);
  put("question", { x: 0, y: 0, z: 1 }, 0, 0, 1 - progress.snap);
}
