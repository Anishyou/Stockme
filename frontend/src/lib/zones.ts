/** Times that belong to a place. A field for date and time has no time zone of its own. */

export interface Zone {
  /** Such as "Europe/Berlin" */
  id: string;
  label: string;
}

export const ownZone = () => new Intl.DateTimeFormat().resolvedOptions().timeZone;

/** The visitor's own first, because every time in this app is shown in it. */
export function zonesToChoose(own = ownZone()): Zone[] {
  const exchanges = [
    { id: "Europe/Berlin", label: "Berlin" },
    { id: "America/New_York", label: "New York" },
  ];
  const name = exchanges.find((zone) => zone.id === own)?.label ?? own.replace(/^.*\//, "").replaceAll("_", " ");
  return [{ id: own, label: `Your time (${name})` }, ...exchanges.filter((zone) => zone.id !== own)];
}

/** As a field for date and time wants it: "2027-04-22T07:00" */
export function wallTime(moment: Date, zone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(moment);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  const year = part("year").padStart(4, "0");
  return `${year}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

const DAY = 86_400_000;

/**
 * A date and time that a report could have. While somebody types the year 2027, the field
 * says 0002, 0020 and 0202 on the way, and those are not it.
 */
export const isWhole = (wall: string) =>
  /^[1-9]\d{3}-/.test(wall) && !Number.isNaN(new Date(`${wall}Z`).getTime());

/**
 * The moments at which the clocks of a place show this time, the earliest first. None if
 * they go forward over it that night, two if they go back over it.
 */
export function momentsAt(wall: string, zone: string): Date[] {
  if (!isWhole(wall)) return [];
  const asUtc = new Date(`${wall}Z`).getTime();
  const ahead = (at: number) => new Date(`${wallTime(new Date(at), zone)}Z`).getTime() - at;
  // The clocks change at most once within these two days.
  const found = [asUtc - DAY, asUtc + DAY]
    .map((near) => asUtc - ahead(near))
    .filter((at) => wallTime(new Date(at), zone) === wall);
  return [...new Set(found)].sort((a, b) => a - b).map((at) => new Date(at));
}

/** Of two moments the first counts: a report time must never be too late. */
export const momentAt = (wall: string, zone: string): Date | null => momentsAt(wall, zone)[0] ?? null;
