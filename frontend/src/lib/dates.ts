/**
 * One way to write a date in the whole interface: "23 Jan 2027". The months stand here,
 * because browsers do not agree on them: some write "Sept".
 */
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const written = (day: number, month: number, year: number) => `${day} ${MONTHS[month] ?? ""} ${year}`;

const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });

/** All in the visitor's own time zone. For a time in another one, see zones.ts. */
export const showTime = (moment: string) => time.format(new Date(moment));

export function showDate(moment: string): string {
  const at = new Date(moment);
  return written(at.getDate(), at.getMonth(), at.getFullYear());
}

export const showMoment = (moment: string) => `${showDate(moment)}, ${showTime(moment)}`;

/** "at 18:04" today, "on 21 Apr 2027, 18:04" on other days. */
export function showWhen(moment: string, now = new Date()): string {
  return new Date(moment).toDateString() === now.toDateString()
    ? `at ${showTime(moment)}`
    : `on ${showMoment(moment)}`;
}

/** For a day without a time, such as a trading day. It is the same day everywhere. */
export function showDay(day: string): string {
  const at = new Date(`${day}T00:00:00Z`);
  return written(at.getUTCDate(), at.getUTCMonth(), at.getUTCFullYear());
}

/** "Tue, 5 Jan 2027", only where it helps to know the day of the week */
export const showWeekday = (day: string) =>
  `${DAYS[new Date(`${day}T00:00:00Z`).getUTCDay()] ?? ""}, ${showDay(day)}`;

/** "28 Dec, 05:30". The year only stands there if it is neither this one nor the next. */
export function showNear(moment: string, now = new Date()): string {
  const at = new Date(moment);
  const ahead = at.getFullYear() - now.getFullYear();
  const day = ahead === 0 || ahead === 1 ? `${at.getDate()} ${MONTHS[at.getMonth()] ?? ""}` : showDate(moment);
  return `${day}, ${showTime(moment)}`;
}
