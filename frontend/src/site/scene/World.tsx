import { useFrame, useThree, type ThreeElements } from "@react-three/fiber";
import { useRef, useState } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  CanvasTexture,
  Data3DTexture,
  InstancedBufferAttribute,
  LinearFilter,
  NormalBlending,
  RedFormat,
  RepeatWrapping,
  type InstancedMesh,
  type ShaderMaterial,
} from "three";
import { scatter } from "../../lib/scatter";
import { noiseBlock, SIDE } from "./noise";
import { numberPicture } from "./number";
import {
  ballFragment,
  ballVertex,
  beamFragment,
  beamVertex,
  glowFragment,
  glowVertex,
  lampFragment,
  lampVertex,
  lineFragment,
  lineVertex,
  shardFragment,
  shardVertex,
  starFragment,
  starVertex,
} from "./shaders";
import {
  along,
  MOST_JUDGES,
  MOST_SHARDS,
  onOrbit,
  TEAM,
  type Item,
  type Kind,
  type Stage,
} from "./stage";

type Colour = [number, number, number];

/** A colour of the page, as the browser knows it from tokens.css */
export function readColour(name: string): Colour {
  const css = getComputedStyle(document.documentElement);
  const hex = Number.parseInt(css.getPropertyValue(name).trim().slice(1), 16);
  return [(hex >> 16) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255];
}

const readColours = (): Record<Kind, Colour> => ({
  pale: readColour("--cream"),
  bull: readColour("--bull"),
  bear: readColour("--bear"),
});

/** Light adds up, so these parts need no order and hide nothing. */
const LIGHT = { transparent: true, depthWrite: false, blending: AdditiveBlending } as const;

/** Everything in the scene, in seven draw calls. Before each frame, `stage` moves on. */
export function World({ stage }: { stage: Stage }) {
  const [colours] = useState(readColours);
  return (
    <>
      <Ball stage={stage} colours={colours} />
      <Glow stage={stage} colours={colours} />
      <Stars colours={colours} />
      <Lines stage={stage} colours={colours} />
      <Swarm
        most={TEAM.length + MOST_JUDGES}
        items={() => stage.agents}
        colours={colours}
        vertexShader={lampVertex}
        fragmentShader={lampFragment}
        {...LIGHT}
      >
        <planeGeometry args={[2, 2]} />
      </Swarm>
      <Swarm
        most={MOST_SHARDS}
        items={() => stage.shards(stage.paths())}
        colours={colours}
        vertexShader={shardVertex}
        fragmentShader={shardFragment}
        transparent
        blending={NormalBlending}
      >
        <octahedronGeometry args={[1, 0]} />
      </Swarm>
      <Beam stage={stage} />
    </>
  );
}

interface Part {
  stage: Stage;
  colours: Record<Kind, Colour>;
}

function ballUniforms({ bull, bear }: Record<Kind, Colour>) {
  const noise = new Data3DTexture(noiseBlock(), SIDE, SIDE, SIDE);
  noise.format = RedFormat;
  noise.minFilter = noise.magFilter = LinearFilter;
  noise.wrapS = noise.wrapT = noise.wrapR = RepeatWrapping;
  noise.unpackAlignment = 1;
  noise.needsUpdate = true;
  const picture = numberPicture();
  return {
    picture,
    uniforms: {
      bull: { value: bull },
      bear: { value: bear },
      noise: { value: noise },
      number: { value: new CanvasTexture(picture.canvas) },
      ...numbers("clock", "calm", "level", "shell", "heat", "seam"),
    },
  };
}

const numbers = (...names: string[]) =>
  Object.fromEntries(names.map((name) => [name, { value: 0 }]));

function set(material: ShaderMaterial | null, values: Record<string, unknown>) {
  if (!material) return;
  for (const [name, value] of Object.entries(values)) {
    const uniform = material.uniforms[name];
    if (uniform) uniform.value = value;
  }
}

/** Sends changed numbers to the graphics card. */
function renew(...attributes: BufferAttribute[]) {
  for (const attribute of attributes) attribute.needsUpdate = true;
}

function Ball({ stage, colours }: Part) {
  const material = useRef<ShaderMaterial>(null);
  const drawn = useRef("");
  const [{ uniforms, picture }] = useState(() => ballUniforms(colours));
  useFrame(() => {
    const { snap, shell, heat } = stage.progress;
    const seam = Math.max(shell > 0 ? 1 : 0, stage.beam * 2 - 1);
    const { clock, level } = stage;
    set(material.current, { clock, calm: snap, level, shell, heat, seam });
    // The number changes only while the ball is made of glass.
    const now = `${stage.answer} ${stage.frame.ball}`;
    if (shell === 0 || drawn.current === "") {
      if (drawn.current === now) return;
      drawn.current = now;
      picture.draw(stage.answer, stage.frame.ball);
      const texture = material.current?.uniforms.number?.value as CanvasTexture | undefined;
      if (texture) texture.needsUpdate = true;
    }
  });
  return (
    <mesh>
      <sphereGeometry args={[1, 96, 64]} />
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        vertexShader={ballVertex}
        fragmentShader={ballFragment}
      />
    </mesh>
  );
}

function Glow({ stage, colours: { bull, bear } }: Part) {
  const material = useRef<ShaderMaterial>(null);
  const [uniforms] = useState(() => ({
    bull: { value: bull },
    bear: { value: bear },
    ...numbers("strength"),
  }));
  useFrame(() => {
    set(material.current, { strength: 1 - 0.55 * stage.progress.shell });
  });
  return (
    <mesh>
      <planeGeometry args={[9, 10.4]} />
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        vertexShader={glowVertex}
        fragmentShader={glowFragment}
        {...LIGHT}
      />
    </mesh>
  );
}

const STARS = 260;

function Stars({ colours }: { colours: Record<Kind, Colour> }) {
  const density = useThree((three) => three.viewport.dpr);
  const material = useRef<ShaderMaterial>(null);
  const [{ places, sizes, alphas, uniforms }] = useState(() => {
    const each = Array.from({ length: STARS }, (_, i) => i);
    return {
      places: Float32Array.from(
        each.flatMap((i) => {
          const far = 4 + scatter(i + 77) * 10;
          const spread = 1 + far / 8;
          return [(scatter(i + 1) - 0.62) * 13 * spread, (scatter(i + 301) - 0.5) * 9 * spread, -far];
        }),
      ),
      sizes: Float32Array.from(each, (i) => 1.6 + scatter(i + 601) ** 3 * 3),
      alphas: Float32Array.from(each, (i) => 0.12 + scatter(i + 901) ** 2 * 0.6),
      uniforms: { cream: { value: colours.pale }, density: { value: 1 } },
    };
  });
  useFrame(() => {
    set(material.current, { density });
  });
  return (
    <points frustumCulled={false}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[places, 3]} />
        <bufferAttribute attach="attributes-size" args={[sizes, 1]} />
        <bufferAttribute attach="attributes-alpha" args={[alphas, 1]} />
      </bufferGeometry>
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        vertexShader={starVertex}
        fragmentShader={starFragment}
        {...LIGHT}
      />
    </points>
  );
}

/** Many copies of one shape in one draw call */
function Swarm({
  most,
  items,
  colours,
  children,
  ...look
}: {
  most: number;
  items: () => Item[];
  colours: Record<Kind, Colour>;
  children: ThreeElements["mesh"]["children"];
} & ThreeElements["shaderMaterial"]) {
  const mesh = useRef<InstancedMesh>(null);
  const [places] = useState(() => new InstancedBufferAttribute(new Float32Array(most * 4), 4));
  const [tints] = useState(() => new InstancedBufferAttribute(new Float32Array(most * 4), 4));
  const [spins] = useState(() => new InstancedBufferAttribute(new Float32Array(most), 1));
  useFrame(() => {
    const shown = items().slice(0, most);
    shown.forEach(({ x, y, z, size, kind, alpha, spin }, i) => {
      places.setXYZW(i, x, y, z, size);
      tints.setXYZW(i, ...colours[kind], alpha);
      spins.setX(i, spin);
    });
    renew(places, tints, spins);
    if (mesh.current) mesh.current.count = shown.length;
  });
  return (
    <instancedMesh ref={mesh} args={[undefined, undefined, most]} frustumCulled={false}>
      {children}
      <shaderMaterial {...look} />
      <primitive object={places} attach="geometry-attributes-place" />
      <primitive object={tints} attach="geometry-attributes-tint" />
      <primitive object={spins} attach="geometry-attributes-spin" />
    </instancedMesh>
  );
}

const RING = 120;
const CURVE = 20;
/** Two ends for each short piece: three orbits, a path for each of the team, and the scale */
const ENDS = 2 * (3 * RING + TEAM.length * CURVE + 1);

/** The orbits, the paths of the claims and the scale of the judges */
function Lines({ stage, colours }: Part) {
  const [{ places, tints }] = useState(() => {
    const places = new BufferAttribute(new Float32Array(ENDS * 3), 3);
    const tints = new BufferAttribute(new Float32Array(ENDS * 4), 4);
    for (let i = 0; i < 3 * RING * 2; i++) {
      const step = (Math.floor(i / 2) % RING) + (i % 2);
      const { x, y, z } = onOrbit(Math.floor(i / 2 / RING), (step / RING) * Math.PI * 2);
      places.setXYZ(i, x, y, z);
      // What is behind the ball is further away, and so a little darker.
      tints.setXYZW(i, ...colours.pale, 0.12 + 0.035 * z);
    }
    return { places, tints };
  });
  const material = useRef<ShaderMaterial>(null);
  const [uniforms] = useState(() => numbers("shell"));
  useFrame(() => {
    set(material.current, { shell: stage.progress.shell });
    let i = 3 * RING * 2;
    for (const path of stage.paths()) {
      for (let piece = 0; piece < CURVE; piece++) {
        for (const u of [piece / CURVE, (piece + 1) / CURVE]) {
          const { x, y, z } = along(path, u);
          places.setXYZ(i, x, y, z);
          tints.setXYZW(i, ...colours[path.kind], 0.3 * path.alpha * (1 - stage.progress.shell));
          i += 1;
        }
      }
    }
    const { scale, reach } = stage.frame;
    for (const end of [-reach, reach]) {
      places.setXYZ(i, scale, end, 0);
      tints.setXYZW(i, ...colours.pale, 0.42 * stage.scaleAlpha);
      i += 1;
    }
    renew(places, tints);
  });
  return (
    <lineSegments frustumCulled={false}>
      <bufferGeometry>
        <primitive object={places} attach="attributes-position" />
        <primitive object={tints} attach="attributes-tint" />
      </bufferGeometry>
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        vertexShader={lineVertex}
        fragmentShader={lineFragment}
        {...LIGHT}
      />
    </lineSegments>
  );
}

function Beam({ stage }: { stage: Stage }) {
  const material = useRef<ShaderMaterial>(null);
  const [uniforms] = useState(() => ({
    from: { value: [0, 0] },
    to: { value: [1, 0] },
    ...numbers("done", "width", "alpha"),
  }));
  useFrame(() => {
    const { frame, answer, beam, progress } = stage;
    const level = answer / 50 - 1;
    set(material.current, {
      from: [frame.scale, level * frame.reach],
      to: [Math.sqrt(1 - level * level), level],
      done: Math.min(1, beam * 2),
      width: 11 / frame.ball,
      alpha: beam > 0 ? 1 - progress.shell : 0,
    });
  });
  return (
    <mesh frustumCulled={false}>
      <planeGeometry args={[1, 1]} />
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        vertexShader={beamVertex}
        fragmentShader={beamFragment}
        {...LIGHT}
      />
    </mesh>
  );
}
