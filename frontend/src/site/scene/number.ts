const SIZE = 1024;

/**
 * The locked answer as a picture that the ball wears. It reaches from -1 to 1 on both axes,
 * so 0.6 is a little less than a third of the ball's width.
 */
export function numberPicture() {
  const canvas = document.createElement("canvas");
  canvas.width = SIZE;
  canvas.height = SIZE;
  const pen = canvas.getContext("2d");
  const css = getComputedStyle(document.documentElement);

  const write = (text: string, font: string, size: number, y: number) => {
    if (!pen) return;
    const px = Math.round((size * SIZE) / 2);
    pen.font = `600 ${px}px ${css.getPropertyValue(font)}`;
    pen.letterSpacing = `${font === "--display" ? -px * 0.04 : 0}px`;
    pen.fillText(text, SIZE / 2, ((1 - y) / 2) * SIZE);
  };

  return {
    canvas,
    /** `ball` is its radius in pixels, so that the small line stays readable on phones. */
    draw(answer: number, ball: number) {
      if (!pen) return;
      pen.clearRect(0, 0, SIZE, SIZE);
      pen.textAlign = "center";
      pen.textBaseline = "middle";
      // The seam runs around the ball at the height of the answer. The text keeps clear of it,
      // in the larger part.
      const seam = answer / 50 - 1;
      const below = seam >= 0 ? Math.min(-0.48, seam - 0.8) : Math.max(-0.12, seam + 0.16);
      write(`${answer}%`, "--display", 0.6, below + 0.4);
      write("chance of a beat", "--body", Math.max(0.115, 12 / ball), below);
    },
  };
}

/** The fonts are there before the number is drawn, or it would keep the wrong one. */
export async function loadFonts(): Promise<void> {
  const css = getComputedStyle(document.documentElement);
  await Promise.all(
    ["--display", "--body"].map((font) =>
      document.fonts.load(`600 20px ${css.getPropertyValue(font)}`, "0%"),
    ),
  );
}
