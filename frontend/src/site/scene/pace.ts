/** The mean time for a frame, in seconds, from which on the scene is too slow to look at */
const TOO_SLOW = 0.055;

/**
 * Tells once a second whether the scene runs too slowly on this device. The first slow second
 * asks for a coarser picture. If the next one is slow as well, a still one has to do.
 */
export function paceKeeper() {
  let frames = 0;
  let seconds = 0;
  let slow = false;
  /** `follows`: the frame before asked for this one. Otherwise its time was mostly rest. */
  return (frame: number, follows: boolean): "too slow" | "coarser" | "fine" => {
    if (!follows) return "fine";
    frames += 1;
    seconds += Math.min(frame, 0.2);
    if (seconds < 1) return "fine";
    const before = slow;
    slow = seconds / frames > TOO_SLOW;
    frames = seconds = 0;
    if (!slow) return "fine";
    return before ? "too slow" : "coarser";
  };
}
