/** The mean time for a frame, in seconds, from which on the scene is too slow to look at */
const TOO_SLOW = 0.055;

/**
 * Tells once a second whether the scene runs too slowly on this device. One long frame, such
 * as the first, is not enough for that.
 */
export function paceKeeper() {
  let frames = 0;
  let seconds = 0;
  return (frame: number): "too slow" | "fine" => {
    frames += 1;
    seconds += Math.min(frame, 0.2);
    if (seconds < 1) return "fine";
    const mean = seconds / frames;
    frames = seconds = 0;
    return mean > TOO_SLOW ? "too slow" : "fine";
  };
}
