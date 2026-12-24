import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(path, "utf8");
const CSS = read("src/styles/tokens.css").replace(/\/\*[\s\S]*?\*\//g, "");
/** Everything the app draws with. The public pages in src/site choose their own. */
const FILES = readdirSync("src", { recursive: true, encoding: "utf8" }).filter(
  (name) => /\.(css|tsx?)$/.test(name) && !/^site\/|\.test\.|^styles\/tokens\.css$/.test(name),
);

function colours(selector: string) {
  const [, block = ""] = CSS.split(`${selector} {`)[1]?.match(/^([\s\S]*?)\n\s*\}/) ?? [];
  const found = [...block.matchAll(/(--[\w-]+):\s*([^;]+);/g)];
  return Object.fromEntries(found.map(([, name = "", value = ""]) => [name, value]));
}
const light = colours(":root");
const dark = colours(':root[data-theme="dark"]');
/** White on blue is the same in both, so the dark version takes it over. */
const SHARED = ["--ball", "--on-blue", "--on-blue-quiet"];

it("gives every colour a value in both versions", () => {
  expect(Object.keys(light).length).toBeGreaterThan(30);
  expect([...Object.keys(dark), ...SHARED].sort()).toEqual(Object.keys(light).sort());
});

it("keeps colours out of every other file", () => {
  const COLOUR = /#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})\b|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch|color)a?\(\s*[\d.]/i;
  expect(FILES.filter((name) => name.endsWith(".css")).length).toBeGreaterThan(40);
  expect(FILES.filter((name) => COLOUR.test(read(`src/${name}`)))).toEqual([]);
});

/** The browser knows which words are colours: "white" is one, "nowrap" is none. "background" is also a property that moves. */
function isColour(word: string) {
  const { style } = document.createElement("i");
  style.color = word;
  return style.color !== "" && !/^(background|currentcolor|transparent|inherit|initial|unset|revert|revert-layer)$/i.test(word);
}

it("keeps the names of colours out as well", () => {
  expect(["white", "RebeccaPurple", "nowrap", "currentColor"].map(isColour)).toEqual([true, true, false, false]);
  const named = FILES.flatMap((name) => {
    const text = read(`src/${name}`).replace(/\/\*[\s\S]*?\*\//g, "");
    const values = name.endsWith(".css")
      ? [...text.matchAll(/[\w-]+:([^;{}]+)[;}]/g)]
      : [...text.matchAll(/\b(?:color|background\w*|border\w*|fill|stroke|\w+Color)(?:=|:\s*)\{?(["'`][^"'`]*)/g)];
    const words = values.flatMap(([, value = ""]) => value.replace(/var\([^)]*\)/g, "").match(/(?<![\w-])[a-z]+(?![\w-])/gi) ?? []);
    return words.filter(isColour).map((word) => `${name}: ${word}`);
  });
  expect(named).toEqual([]);
});

it("uses only names that have a value", () => {
  const all = readdirSync("src", { recursive: true, encoding: "utf8" }).filter((name) => /\.(css|tsx?)$/.test(name) && !name.includes(".test."));
  // Set in a style sheet, also in the one of src/site, or by a component
  const known = new Set(all.flatMap((name) => read(`src/${name}`).match(/--[\w-]+(?=:|["'`]\]?:)/g) ?? []));
  const missing = FILES.flatMap((name) =>
    [...read(`src/${name}`).matchAll(/var\((--[\w-]+)/g)].filter(([, token = ""]) => !known.has(token)).map(([, token]) => `${name}: ${token ?? ""}`),
  );
  expect(missing).toEqual([]);
});

it("colours the bar of the browser like the header", () => {
  expect(read("index.html")).toContain(`name="theme-color" content="${light["--surface"] ?? ""}"`);
  const bar = `{ light: "${light["--surface"] ?? ""}", dark: "${dark["--surface"] ?? ""}" }`;
  expect(read("public/theme.js")).toContain(bar);
});

function brightness(hex: string) {
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((at) => {
    const part = parseInt(hex.slice(at, at + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const PLAIN = ["page", "surface", "surface-2"];
const STATES = ["good", "warn", "bad"];
const SIDES = ["bull", "bear"];
const TINTS = [...STATES, ...SIDES].map((name) => `${name}-tint`);
/** Text or mark, the grounds it stands on, and how far it has to stand out */
const PAIRS: [string, string[], number][] = [
  ["text", [...PLAIN, ...TINTS, "tint"], 4.5],
  ["text-quiet", [...PLAIN, ...TINTS, "tint"], 4.5],
  ["blue", [...PLAIN, ...TINTS], 4.5],
  ["on-tint", ["tint"], 4.5],
  ["on-blue", ["blue-fill", "blue-press"], 4.5],
  ["on-blue-quiet", ["blue-fill"], 4.5],
  ...STATES.map((name): [string, string[], number] => [name, ["page", "surface", `${name}-tint`], 4.5]),
  ...SIDES.map((name): [string, string[], number] => [`${name}-text`, [`${name}-tint`], 4.5]),
  ...SIDES.map((name): [string, string[], number] => [`${name}-line`, ["page", "surface", `${name}-tint`], 3]),
  ["edge-strong", PLAIN, 3],
];

describe.each([
  ["light", light],
  ["dark", { ...light, ...dark }],
])("the %s version", (_name, values: Record<string, string>) => {
  const contrast = (one: string, other: string) => {
    const [low = 0, high = 0] = [brightness(one), brightness(other)].sort((a, b) => a - b);
    return (high + 0.05) / (low + 0.05);
  };

  it.each(PAIRS)("shows %s clearly on %s", (mark, grounds, least) => {
    const weak = grounds
      .map((ground) => [ground, contrast(values[`--${mark}`] ?? "", values[`--${ground}`] ?? "")] as const)
      .filter(([, reached]) => !(reached >= least));
    expect(weak).toEqual([]);
  });

  it("shows white clearly everywhere on the ball", () => {
    const parts = values["--ball"]?.match(/#[\da-f]{6}/g) ?? [];
    expect(parts).toHaveLength(3);
    for (const part of parts) expect(contrast(values["--on-blue"] ?? "", part)).toBeGreaterThanOrEqual(4.5);
  });
});
