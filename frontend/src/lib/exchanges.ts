import type { Country } from "../api/types";
import { momentAt, wallTime } from "./zones";

/** The usual hours of the home exchanges on their own clocks, as in the backend's calendar.py */
const EXCHANGES: Record<Country, { place: string; zone: string; opens: string; closes: string }> = {
  US: { place: "New York", zone: "America/New_York", opens: "09:30", closes: "16:00" },
  DE: { place: "Xetra", zone: "Europe/Berlin", opens: "09:00", closes: "17:35" },
};

export const placeOf = (country: Country) => EXCHANGES[country].place;

export interface Hours {
  opens: Date;
  closes: Date;
}

const DAY = 86_400_000;

/**
 * When the exchange is open next, or now. Worked out from its own clocks, because Europe and
 * the United States change theirs on different days. Holidays are not known here.
 */
export function nextHours(country: Country, now: Date): Hours {
  const { zone, opens, closes } = EXCHANGES[country];
  for (let ahead = 0; ; ahead++) {
    const day = wallTime(new Date(now.getTime() + ahead * DAY), zone).slice(0, 10);
    const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
    const [from, to] = [momentAt(`${day}T${opens}`, zone), momentAt(`${day}T${closes}`, zone)];
    if (weekday % 6 !== 0 && from && to && to > now) return { opens: from, closes: to };
  }
}

const clock = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Berlin",
  hour: "2-digit",
  minute: "2-digit",
});

/** "15:30", on the clocks in Germany */
export const inGermany = (moment: Date) => clock.format(moment);
