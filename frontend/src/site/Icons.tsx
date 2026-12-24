/** The few signs of the public pages. What they mean always stands beside them or in a label. */
const PATHS = {
  pause: "M7 5h3.4v14H7zM13.6 5H17v14h-3.4z",
  play: "M8 5l11 7-11 7z",
  menu: "M4 6.5h16M4 12h16M4 17.5h16",
  close: "M6 6l12 12M18 6L6 18",
  lock: "M7.5 11V8.2a4.5 4.5 0 019 0V11M6 11h12v9H6z",
  check: "M5 12.6l4.4 4.2L19 7.4",
} as const;

const FILLED = ["pause", "play"];

export function Icon({ name, size = 20 }: { name: keyof typeof PATHS; size?: number }) {
  const filled = FILLED.includes(name);
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      fill={filled ? "currentColor" : "none"}
      stroke={filled ? "none" : "currentColor"}
      strokeWidth={2.2}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
