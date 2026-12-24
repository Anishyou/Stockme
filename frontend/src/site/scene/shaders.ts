/**
 * The drawing code for the graphics card. Colours are written as they appear on the page, so
 * no light or colour maths of three.js is involved.
 */

const COLOURS = /* glsl */ `
  uniform vec3 bull;
  uniform vec3 bear;
`;

export const ballVertex = /* glsl */ `
  varying vec3 spot;
  void main() {
    spot = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

/**
 * First glass, in which orange and blue push against each other, then a solid shell that
 * closes from the height of the answer to both poles.
 */
export const ballFragment = /* glsl */ `
  precision highp sampler3D;
  ${COLOURS}
  uniform sampler3D noise;
  uniform sampler2D number;
  uniform float clock, calm, level, shell, heat, seam;
  varying vec3 spot;

  float cloud(vec3 q) { return texture(noise, q * 0.25).r; }

  vec3 inside(vec3 n, vec3 view) {
    // The glass bends the look into it a little.
    vec3 ray = refract(-view, n, 0.9);
    float depth = -2.0 * dot(n, ray);
    // Each pixel starts at a slightly different depth, which hides the few steps.
    float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
    float c = cos(clock * 0.22), s = sin(clock * 0.22);
    vec3 light = vec3(0.022, 0.024, 0.04);
    for (int i = 0; i < 16; i++) {
      vec3 q = n + ray * depth * (float(i) + grain) / 16.0;
      q.xz = mat2(c, s, -s, c) * q.xz;
      float push = cloud(q * 2.1 + vec3(0.0, -clock * 0.32, clock * 0.16)) - 0.5;
      float side = q.y - level + (1.0 - calm) * push * 2.1;
      float front = exp(-abs(side) * (15.0 - 5.0 * heat));
      float smoke = smoothstep(0.5, 0.8, cloud(q * 3.4 + vec3(clock * 0.12, clock * 0.2, 0.0)));
      vec3 colour = mix(bull, bear, smoothstep(-0.1, 0.1, side));
      light += colour * (0.007 + 0.085 * front + 0.04 * smoke * (1.0 - calm)) * (1.0 + 0.35 * heat);
    }
    return light;
  }

  vec3 solid(vec3 n, vec3 view) {
    vec3 sun = normalize(vec3(-0.45, 0.62, 0.64));
    float lit = smoothstep(-0.35, 1.0, dot(n, sun));
    vec3 colour = mix(vec3(0.34, 0.285, 0.225), vec3(0.985, 0.95, 0.885), lit);
    // The two sides still shine on it from above and below.
    float rim = pow(1.0 - max(dot(n, view), 0.0), 3.0);
    colour += rim * (bear * 0.34 * smoothstep(0.0, 0.9, n.y) + bull * 0.42 * smoothstep(0.0, 0.9, -n.y));
    colour += 0.1 * pow(max(dot(n, normalize(sun + view)), 0.0), 28.0);
    // The number is pressed into the surface: its lower edge catches the light.
    vec2 at = spot.xy * 0.5 + 0.5;
    float ink = texture2D(number, at).a * step(0.0, spot.z) * smoothstep(0.35, 0.6, shell);
    float edge = texture2D(number, at + vec2(-0.0012, 0.0028)).a * step(0.0, spot.z);
    colour += 0.22 * max(edge - ink, 0.0) * smoothstep(0.6, 1.0, shell);
    return mix(colour, vec3(0.095, 0.078, 0.05), ink * 0.96);
  }

  void main() {
    vec3 n = normalize(spot);
    vec3 view = normalize(cameraPosition - spot);
    float away = 1.0 - max(dot(n, view), 0.0);
    vec3 colour = vec3(0.0);
    if (shell < 1.0) {
      colour = inside(n, view);
      colour += mix(bull, bear, smoothstep(-0.7, 0.7, n.y)) * pow(away, 2.6) * 0.85;
      vec3 shine = normalize(vec3(-0.45, 0.62, 0.64) + view);
      colour += 0.4 * pow(max(dot(n, shine), 0.0), 90.0);
    }

    // How far this point is from the answer's height, on the way to the pole
    float way = n.y > level ? (n.y - level) / (1.0 - level) : (level - n.y) / (1.0 + level);
    if (shell > 0.0) {
      float closed = 1.0 - smoothstep(shell * 1.06 - 0.03, shell * 1.06, way);
      colour = mix(colour, solid(n, view), closed);
      colour += vec3(1.0, 0.95, 0.86) * exp(-abs(way - shell) * 22.0) * step(shell, 0.999) * 0.8;
    }

    // The middle answer runs around the ball and stays as a seam.
    float line = 1.0 - smoothstep(0.004, 0.011, abs(n.y - level));
    float reached = smoothstep(1.0 - 2.0 * seam, 1.04 - 2.0 * seam, n.x);
    colour += vec3(1.0, 0.98, 0.94) * line * reached * step(0.001, seam) * (1.0 - shell);
    float lip = 1.0 - smoothstep(0.003, 0.012, abs(n.y - level + 0.011));
    colour = mix(colour, colour * 0.42, line * smoothstep(0.9, 1.0, shell));
    colour += 0.1 * lip * smoothstep(0.9, 1.0, shell);

    // The bright edge fades into the dark within a pixel or two, or it would look jagged.
    float facing = dot(n, view);
    colour *= smoothstep(0.0, fwidth(facing) * 1.2, facing);
    gl_FragColor = vec4(colour, 1.0);
  }
`;

export const glowVertex = /* glsl */ `
  varying vec2 spot;
  void main() {
    spot = position.xy;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

/** The light of both sides behind the ball */
export const glowFragment = /* glsl */ `
  ${COLOURS}
  uniform float strength;
  varying vec2 spot;
  float glow(float y) {
    float far = clamp(length(spot - vec2(0.0, y)) / 3.4, 0.0, 1.0);
    return pow(1.0 - far, 3.0) * smoothstep(1.0, 0.8, far);
  }
  void main() {
    vec3 light = bull * glow(-1.5) * 0.36 + bear * glow(1.5) * 0.3;
    // A little noise keeps the dark gradient from showing bands.
    float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5;
    gl_FragColor = vec4(light * strength + grain / 255.0, 1.0);
  }
`;

/** `place` is the middle and the size, `tint` the colour and how much of it is there. */
export const lampVertex = /* glsl */ `
  attribute vec4 place;
  attribute vec4 tint;
  varying vec2 corner;
  varying vec4 colour;
  void main() {
    corner = position.xy;
    colour = tint;
    vec4 middle = modelViewMatrix * vec4(place.xyz, 1.0);
    gl_Position = projectionMatrix * (middle + vec4(position.xy * place.w, 0.0, 0.0));
  }
`;

/** An agent: a small lamp with a soft glow around it */
export const lampFragment = /* glsl */ `
  varying vec2 corner;
  varying vec4 colour;
  void main() {
    float far = length(corner);
    if (far > 1.0) discard;
    float glow = (0.6 * exp(-far * far * 26.0) + 0.3 * exp(-far * far * 5.0)) * (1.0 - far);
    float disc = 1.0 - smoothstep(0.105, 0.125, far);
    float height = sqrt(max(0.0, 1.0 - far * far / 0.0156));
    vec3 lamp = mix(colour.rgb, vec3(1.0), 0.45 + 0.5 * height);
    gl_FragColor = vec4(mix(colour.rgb * glow, lamp, disc) * colour.a, 1.0);
  }
`;

/** A claim: a small splinter that tumbles on its way */
export const shardVertex = /* glsl */ `
  attribute vec4 place;
  attribute vec4 tint;
  attribute float spin;
  varying vec4 colour;
  void main() {
    float a = spin, b = spin * 1.3;
    mat3 roll = mat3(cos(a), sin(a), 0.0, -sin(a), cos(a), 0.0, 0.0, 0.0, 1.0);
    mat3 tip = mat3(1.0, 0.0, 0.0, 0.0, cos(b), sin(b), 0.0, -sin(b), cos(b));
    vec3 thin = vec3(1.0, 0.62, 0.22);
    vec3 facet = normalize(roll * tip * (normal / thin));
    float light = 0.6 + 0.4 * max(dot(facet, normalize(vec3(-0.45, 0.62, 0.64))), 0.0);
    colour = vec4(mix(tint.rgb, vec3(1.0), 0.35 + 0.45 * light) * light, tint.a);
    gl_Position = projectionMatrix *
      modelViewMatrix * vec4(place.xyz + roll * tip * (position * thin) * place.w, 1.0);
  }
`;

export const shardFragment = /* glsl */ `
  varying vec4 colour;
  void main() { gl_FragColor = colour; }
`;

export const lineVertex = /* glsl */ `
  attribute vec4 tint;
  varying vec4 colour;
  varying vec3 spot;
  void main() {
    colour = tint;
    spot = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

/** Nothing crosses the locked number. */
export const lineFragment = /* glsl */ `
  uniform float shell;
  varying vec4 colour;
  varying vec3 spot;
  void main() {
    float over = step(0.0, spot.z) * (1.0 - smoothstep(1.0, 1.25, length(spot.xy)));
    gl_FragColor = vec4(colour.rgb * colour.a * (1.0 - shell * over), 1.0);
  }
`;

export const starVertex = /* glsl */ `
  attribute float size;
  attribute float alpha;
  uniform float density;
  varying float bright;
  void main() {
    bright = alpha;
    gl_PointSize = size * density;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const starFragment = /* glsl */ `
  uniform vec3 cream;
  varying float bright;
  void main() {
    float far = length(gl_PointCoord - 0.5) * 2.0;
    gl_FragColor = vec4(cream * bright * (1.0 - smoothstep(0.4, 1.0, far)), 1.0);
  }
`;

/** The way of the middle answer from the scale into the ball */
export const beamVertex = /* glsl */ `
  uniform vec2 from, to;
  uniform float done, width;
  varying float across;
  void main() {
    vec2 way = to - from;
    vec2 side = normalize(vec2(-way.y, way.x));
    across = position.y * 2.0;
    vec2 spot = from + way * (position.x + 0.5) * done + side * across * width;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(spot, 0.0, 1.0);
  }
`;

export const beamFragment = /* glsl */ `
  uniform float alpha;
  varying float across;
  void main() {
    float far = abs(across);
    float light = exp(-far * far * 60.0) + 0.3 * exp(-far * far * 9.0) * (1.0 - far);
    gl_FragColor = vec4(vec3(1.0, 0.98, 0.94) * light * alpha, 1.0);
  }
`;
