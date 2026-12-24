const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long" });
const shortDay = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

/** All in the visitor's own time zone. For a time in another one, see zones.ts. */
export const showTime = (moment: string) => time.format(new Date(moment));

export const showDate = (moment: string) => shortDay.format(new Date(moment));

export const showMoment = (moment: string) => `${showDate(moment)}, ${showTime(moment)}`;

/** "at 18:04" today, "on 21 April, 18:04" on other days. */
export function showWhen(moment: string, now = new Date()): string {
  const then = new Date(moment);
  return then.toDateString() === now.toDateString()
    ? `at ${time.format(then)}`
    : `on ${day.format(then)}, ${time.format(then)}`;
}
