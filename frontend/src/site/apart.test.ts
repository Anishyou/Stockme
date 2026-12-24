import { expect, it } from "vitest";

const SOURCES = import.meta.glob<string>(["/src/**/*.{ts,tsx}", "!/src/**/*.test.*"], {
  query: "?raw",
  import: "default",
  eager: true,
});
/** Types leave no trace in the bundle, so they do not count. */
const IMPORTS = /(?:import|export)\s+(?!type\b)(?:[^"';]*?from\s+)?"([^"]+)"/g;
const LATER = /import\("([^"]+)"\)/g;

/** All files and packages that come with one file. `later` adds what is loaded on demand. */
function bundle(entry: string, later = true): string[] {
  const found = new Set<string>();
  const visit = (name: string) => {
    if (found.has(name)) return;
    found.add(name);
    const code = SOURCES[name];
    if (code === undefined) return;
    for (const pattern of later ? [IMPORTS, LATER] : [IMPORTS]) {
      for (const [, path = ""] of code.matchAll(pattern)) {
        if (!path.startsWith(".")) {
          visit(path);
          continue;
        }
        const { pathname } = new URL(path, `file://${name}`);
        visit([pathname, `${pathname}.ts`, `${pathname}.tsx`].find((p) => p in SOURCES) ?? pathname);
      }
    }
  };
  visit(entry);
  return [...found];
}

const APP = /^\/src\/(api|run|main)/;
const SCENE = /^(three|@react-three)|\/site\/scene\/World/;

it.each(["/src/site/welcome-page.tsx", "/src/site/next-page.tsx"])(
  "%s brings no code of the app and no address of the API",
  (entry) => {
    const files = bundle(entry);
    expect(files.length).toBeGreaterThan(15);
    // Everything not listed here is the app, also screens that do not exist yet.
    const own = files.filter((name) => name.startsWith("/src/"));
    expect(own.filter((name) => !/^\/src\/(site|ui|lib|styles)\//.test(name))).toEqual([]);
    expect(own.filter((name) => SOURCES[name]?.includes("/api"))).toEqual([]);
  },
);

it("loads three.js only for the landing page, and only after its text", () => {
  expect(bundle("/src/site/welcome-page.tsx").some((name) => SCENE.test(name))).toBe(true);
  expect(bundle("/src/site/welcome-page.tsx", false).filter((name) => SCENE.test(name))).toEqual([]);
  expect(bundle("/src/site/next-page.tsx").filter((name) => SCENE.test(name))).toEqual([]);
});

it("keeps the app free of the public pages", () => {
  const files = bundle("/src/main.tsx");
  expect(files.some((name) => APP.test(name))).toBe(true);
  expect(files.filter((name) => SCENE.test(name) || name.startsWith("/src/site/"))).toEqual([]);
});

it("keeps the preview of investing away from the API and from storage", () => {
  const files = bundle("/src/invest/InvestPage.tsx").filter((name) => name.startsWith("/src/"));
  expect(files.length).toBeGreaterThan(10);
  expect(files.filter((name) => name.startsWith("/src/api/"))).toEqual([]);
  const reaches = /\/api\b|\bfetch\(|XMLHttpRequest|sendBeacon|WebSocket|(local|session)Storage|indexedDB/;
  expect(files.filter((name) => reaches.test(SOURCES[name] ?? ""))).toEqual([]);
});
