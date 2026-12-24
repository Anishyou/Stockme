/** Class names in one string. What does not apply is left out. */
export const cx = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(" ");
