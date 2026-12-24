import type { Picture, Tone } from "./picture";
import type { Spot, View } from "./view";

/** At most two points of the screen for each pixel. More costs time and nobody sees it. */
export const MOST_DENSE = 2;

/** A dash and a gap, in pixels */
export const DASHES = [7, 9];

export type Colours = Record<Tone | "ground" | "ink" | "clear", string>;

/** The colours stand in the style sheets. A canvas has to ask for them. */
export function coloursOf(element: Element): Colours {
  const style = getComputedStyle(element);
  const of = (name: string) => style.getPropertyValue(name).trim();
  return {
    white: of("--on-blue"),
    bull: of("--bull-on-blue"),
    bear: of("--bear-on-blue"),
    ground: of("--blue-fill"),
    ink: of("--on-tint"),
    clear: of("--clear-on-blue"),
  };
}

function trace(pen: CanvasRenderingContext2D, points: Spot[]) {
  pen.beginPath();
  for (const { x, y } of points) pen.lineTo(x, y);
}

/** Draws one picture over the last one. */
export function paint(
  pen: CanvasRenderingContext2D,
  { ridges, lines, dots, labels }: Picture,
  { width, height }: View,
  colours: Colours,
  density: number,
) {
  pen.setTransform(density, 0, 0, density, 0, 0);
  pen.globalAlpha = 1;
  pen.clearRect(0, 0, width, height);
  pen.lineJoin = "round";
  pen.lineCap = "round";

  for (const { points, top, foot, floor, haze, alpha, width: thick } of ridges) {
    trace(pen, points);
    pen.globalAlpha = alpha;
    pen.strokeStyle = colours.white;
    // Twice as thick, because its ground covers the lower half
    pen.lineWidth = thick * 2;
    pen.stroke();
    pen.lineTo(points.at(-1)?.x ?? 0, floor);
    pen.lineTo(points[0]?.x ?? 0, floor);
    pen.closePath();
    pen.globalAlpha = 1;
    pen.fillStyle = colours.ground;
    pen.fill();
    const mist = pen.createLinearGradient(0, top, 0, foot);
    mist.addColorStop(0, colours.white);
    // Not "transparent", which is black in some browsers and turns the haze grey
    mist.addColorStop(1, colours.clear);
    pen.globalAlpha = haze;
    pen.fillStyle = mist;
    pen.fill();
  }

  for (const { points, width: thick, alpha, tone, dashed } of lines) {
    trace(pen, points);
    pen.globalAlpha = alpha;
    pen.strokeStyle = colours[tone];
    pen.lineWidth = thick;
    pen.setLineDash(dashed ? DASHES : []);
    pen.stroke();
  }
  pen.setLineDash([]);

  pen.textAlign = "center";
  pen.textBaseline = "middle";
  for (const { x, y, r, alpha, tone, text, clear = 0 } of dots) {
    pen.beginPath();
    pen.arc(x, y, r, 0, Math.PI * 2);
    pen.globalAlpha = alpha;
    pen.fillStyle = colours[tone];
    pen.fill();
    if (!text || clear <= 0) continue;
    pen.globalAlpha = alpha * clear;
    pen.fillStyle = colours.ink;
    pen.font = `700 ${r > 13 ? 14 : 12}px "Inter Variable", system-ui, sans-serif`;
    pen.fillText(text, x, y + 0.5);
  }

  // The ground around a word keeps the lines away from it.
  pen.globalAlpha = 1;
  pen.font = `600 13px "Inter Variable", system-ui, sans-serif`;
  pen.lineWidth = 9;
  pen.strokeStyle = colours.ground;
  pen.fillStyle = colours.white;
  for (const { x, y, text, side } of labels) {
    pen.textAlign = side;
    pen.strokeText(text, x, y);
    pen.fillText(text, x, y);
  }
}
