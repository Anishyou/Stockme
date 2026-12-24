import { readFileSync } from "node:fs";
import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import Landscape from "./Landscape";
import { picture } from "./picture";
import { Story } from "./story";
import { viewFor } from "./view";

const view = viewFor({ width: 374, height: 766, rim: 12, below: 334, beside: 340, bar: 634 });

it("gives up in peace if the canvas throws while it draws", () => {
  const pen = {
    setTransform: () => {
      throw new Error("Out of memory");
    },
  };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(pen as never);
  const onFail = vi.fn();
  render(<Landscape view={view} story={new Story([50])} running={false} onFail={onFail} />);
  expect(onFail).toHaveBeenCalled();
});

// Read from the disk, because the tests get no styles from an import.
const look = readFileSync("src/site/look.css", "utf8");
const tokens = readFileSync("src/styles/tokens.css", "utf8");

/** Red, green and blue of a colour in the style sheets, from 0 to 1 */
const colour = (css: string, name: string) => {
  const hex = new RegExp(`${name}: #(\\w{6})`).exec(css)?.[1] ?? "";
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
};
const light = (rgb: number[]) => {
  const [r = 0, g = 0, b = 0] = rgb.map((c) =>
    c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

it("shows bull and bear by 3 to 1, also where the haze is thickest", () => {
  const haze = Math.max(...picture(new Story([50]), view).ridges.map((ridge) => ridge.haze));
  const ground = colour(tokens, "--blue-fill").map((c) => c + (1 - c) * haze);
  for (const side of ["--bull-on-blue", "--bear-on-blue"]) {
    const contrast = (light(colour(look, side)) + 0.05) / (light(ground) + 0.05);
    expect(contrast).toBeGreaterThanOrEqual(3);
  }
});
