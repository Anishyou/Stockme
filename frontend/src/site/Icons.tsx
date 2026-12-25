/** The few signs of the public pages. What they mean always stands beside them or in a label. */
const PATHS = {
  pause: "M8.6 7v10M15.4 7v10",
  play: "M8.8 7.4v9.2l7.6-4.6z",
  menu: "M4 6.5h16M4 12h16M4 17.5h16",
  close: "M6 6l12 12M18 6L6 18",
  lock: "M7.5 11V8.2a4.5 4.5 0 019 0V11M6 11h12v9H6z",
  check: "M5 12.6l4.4 4.2L19 7.4",
  sun: "M12 8a4 4 0 100 8 4 4 0 000-8zM12 2.6v2M12 19.4v2M2.6 12h2M19.4 12h2M5.4 5.4l1.4 1.4M17.2 17.2l1.4 1.4M5.4 18.6l1.4-1.4M17.2 6.8l1.4-1.4",
  moon: "M20 14.2A8.2 8.2 0 119.8 4a6.6 6.6 0 0010.2 10.2z",
  down: "M6 9.5l6 6 6-6",
} as const;

/** These two are drawn with a thick round pen, and filled where there is something to fill. */
const BOLD = ["pause", "play"];

export function Icon({ name, size = 20 }: { name: keyof typeof PATHS; size?: number }) {
  const bold = BOLD.includes(name);
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      fill={bold ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={bold ? 3.6 : 2.2}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
